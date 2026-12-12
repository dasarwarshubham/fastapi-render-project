from fastapi import File, Form, UploadFile
from pydantic import BaseModel, ConfigDict


# Input Schema (POST, PUT, and PATCH)
class BlogCreate(BaseModel):
    title: str | None = None
    content: str | None = None
    image: UploadFile | None = None

    @classmethod
    def as_form(
        cls,
        title: str | None = Form(None),
        content: str | None = Form(None),
        image: UploadFile | None = File(None),
    ) -> "BlogCreate":
        return cls(title=title, content=content, image=image)


# Output Schema
class BlogResponse(BaseModel):
    id: int
    title: str
    content: str
    image: str | None = None

    model_config = ConfigDict(from_attributes=True)
