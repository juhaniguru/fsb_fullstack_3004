import datetime
import os
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from dotenv import load_dotenv
from sqlalchemy.orm import Session

import models
from custom_exceptions.conflict_exception import ConflictException
from custom_exceptions.unauthorized_exception import UnauthorizedException
from services.abc_user_service import ABCUserService

load_dotenv()


class UserService(ABCUserService):

    def __init__(self, _repository: Session):
        self._repository = _repository
        self.ph = PasswordHasher()

    def get_user_by_username(self, username: str) -> models.User | None:
        return self._repository.query(models.User).filter_by(username=username).first()

    def register(self, username: str, password: str) -> models.User:
        if self.get_user_by_username(username) is not None:
            raise ConflictException('username is already taken')

        # argon2.hash palauttaa merkkijonon, johon on pakattu sekä
        # algoritmin tunniste, parametrit, salt että itse hash.
        # Erillistä salt-saraketta ei siis tarvita.
        hashed_password = self.ph.hash(password)

        user = models.User(
            username=username,
            hashed_password=hashed_password,
            role='borrower',
        )

        self._repository.add(user)
        self._repository.commit()

        return user

    def login(self, username: str, password: str) -> str:
        user = self.get_user_by_username(username)


        if user is None:
            raise UnauthorizedException('username or password incorrect')


        try:
            self.ph.verify(user.hashed_password, password)
        except VerifyMismatchError:
            raise UnauthorizedException('username or password incorrect')

        # Tokenin luonti pitäisi siirtää tools-paketiiin SymmetricTokenTool-luokkaan,
        # ja injektoida siitä instanssi tänne.
        # nyt login-metodi tekee kahta asiaa ja koodia pitää muuttaa, jos
        # token muuttuu jwe:ksi, tai se tehdään asymmetrisesti
        # tämä loginin koodi muuttuu, mitä ei saisi tapahtua

        # login-mekanismi ei saa olla riippuvainen siitä
        # millainen token tehdään

        token_key = os.getenv('TOKEN_KEY')

        payload = {
            'sub': str(user.id),
            'name': user.username,
            'role': user.role,
            'jti': str(uuid.uuid4()),
            'exp': datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=7),
        }

        return jwt.encode(payload, token_key, algorithm='HS512')

    def get_user_by_access_token(self, access_token: str) -> models.User | None:
        token_key = os.getenv('TOKEN_KEY')

        try:
            payload = jwt.decode(access_token, token_key, algorithms=['HS512'])
        except jwt.PyJWTError:
            return None

        return self._repository.query(models.User).filter_by(id=int(payload['sub'])).first()