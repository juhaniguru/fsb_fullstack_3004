from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from factories.services import user_service_factory
from services.abc_user_service import ABCUserService

oauth2_scheme = HTTPBearer()

AuthHeader = Annotated[HTTPAuthorizationCredentials, Depends(oauth2_scheme)]
UserSrv = Annotated[ABCUserService, Depends(user_service_factory)]


def get_logged_in_user(authorization:AuthHeader ,
                       _user_service: UserSrv):
    user = _user_service.get_user_by_access_token(authorization.credentials)

    if user is None:
        raise HTTPException(status_code=401, detail='Unauthorized')

    return user

#@router.post('/me')
#def get_me(logged_in_user: models.User = Depends(get_logged_in_user)):