from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StrictBool,
    StringConstraints,
)


def limited(size):
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=size)


Identifier = Annotated[int, Field(gt=0, le=2**63 - 1)]
Name = Annotated[str, limited(60)]
Password = Annotated[SecretStr, Field(min_length=8, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    login: Annotated[
        str, StringConstraints(pattern=r"^[a-zA-Z0-9_]{3,32}$", to_lower=True)
    ]
    password: Password


class Registration(Login):
    first_name: Name
    last_name: Name


class Change(Input):
    old_password: Password
    new_password: Password


class Refresh(Input):
    refresh_token: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]


class Topic(Input):
    name: Name


class Post(Input):
    title: Annotated[str, limited(200)]
    content: Annotated[str, limited(50000)]
    category_id: Identifier
    published: StrictBool = False


class Message(Input):
    text: Annotated[str, limited(2000)]


class Review(Input):
    approved: StrictBool
