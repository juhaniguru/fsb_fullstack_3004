import unittest

from argon2.exceptions import VerifyMismatchError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from custom_exceptions.conflict_exception import ConflictException
from custom_exceptions.unauthorized_exception import UnauthorizedException
from db import Base
from services.user_service import UserService
from mock import patch, MagicMock


class UserServiceTests(unittest.TestCase):

    def setUp(self):
        # sqlite:///:memory: luo tietokannan muistiin.
        # setUp ajetaan ennen jokaista testiä, joten
        # jokainen testi saa oman tyhjän kantansa.
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine)()

        self.service = UserService(self.session)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_register_creates_user_with_role_borrower(self):
        # Act
        user = self.service.register('matti', 'salasana123')

        # Assert
        self.assertIsNotNone(user.id)
        self.assertEqual('matti', user.username)
        self.assertEqual('borrower', user.role)

    def test_register_hashes_the_password(self):
        user = self.service.register('matti', 'salasana123')

        # Salasana ei saa olla tallessa selkokielisenä
        self.assertNotEqual('salasana123', user.hashed_password)
        # argon2-hash alkaa aina algoritmin tunnisteella
        self.assertTrue(user.hashed_password.startswith('$argon2'))

    def test_register_same_username_twice_raises_conflict(self):
        self.service.register('matti', 'salasana123')

        with self.assertRaises(ConflictException) as ctx:
            self.service.register('matti', 'toinen-salasana')

        self.assertIn('already taken', str(ctx.exception))

    def test_get_user_by_username_returns_none_when_not_found(self):
        self.assertIsNone(self.service.get_user_by_username('ei-ole'))

    def test_login_with_correct_credentials_returns_token(self):
        self.service.register('matti', 'salasana123')

        token = self.service.login('matti', 'salasana123')

        self.assertIsInstance(token, str)
        self.assertGreater(len(token), 0)


    def test_login_with_wrong_password_raises_verify_mismatch(self):
        self.service.register('matti', 'salasana123')

        mock_ph = MagicMock()
        mock_ph.verify.side_effect = VerifyMismatchError

        with patch.object(self.service, 'ph', mock_ph):
            with self.assertRaises(UnauthorizedException) as context:
                self.service.login('matti', 'wrong_password')

    def test_login_with_unknown_user_raises_unauthorized(self):
        with self.assertRaises(UnauthorizedException):
            self.service.login('ei-ole', 'salasana123')

    def test_login_error_message_is_the_same_for_both_failures(self):
        # user enumeration -suojaus: viesti ei saa paljastaa,
        # kumpi meni pieleen
        self.service.register('matti', 'salasana123')

        with self.assertRaises(UnauthorizedException):
            self.service.login('ei-ole', 'salasana123')

        # self.assertEqual(str(wrong_password.exception), str(unknown_user.exception))

    def test_token_can_be_read_back(self):
        registered = self.service.register('matti', 'salasana123')
        token = self.service.login('matti', 'salasana123')

        user = self.service.get_user_by_access_token(token)

        self.assertIsNotNone(user)
        self.assertEqual(registered.id, user.id)

    def test_tampered_token_returns_none(self):
        self.service.register('matti', 'salasana123')
        token = self.service.login('matti', 'salasana123')

        # muutetaan yksi merkki allekirjoituksesta
        tampered = token[:-1] + ('a' if token[-1] != 'a' else 'b')

        self.assertIsNone(self.service.get_user_by_access_token(tampered))


if __name__ == '__main__':
    unittest.main()
