import os
import shutil
import uuid
from urllib.parse import unquote, urlparse

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

import models
import schemas
from auth import create_token, verify_token
from config import settings
from database import SessionLocal, engine

models.Base.metadata.create_all(bind=engine)
origins = settings.origins

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,  # allowed FE
    allow_credentials=True,
    allow_methods=["*"],  # GET,PUT,POST,DELETE
    allow_headers=["*"],
)


# Step 1: Check if upload folder exists
UPLOAD_DIR = settings.UPLOAD_DIR

if not os.path.exists(UPLOAD_DIR):
    os.makedirs(UPLOAD_DIR)

# Step 2: Static file setup
# URL: <BASE_URL>/files/<filename>
app.mount("/files", StaticFiles(directory=UPLOAD_DIR), name="files")


# DB Dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Helper to save file with a unique prefix and generate dynamic URL
def save_file(file: UploadFile, request: Request) -> str:
    original_filename = os.path.basename(file.filename or "")
    if not original_filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File not selected"
        )

    unique_filename = f"{uuid.uuid4().hex[:8]}_{original_filename}"
    file_path = os.path.join(UPLOAD_DIR, unique_filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    return str(request.url_for("files", path=unique_filename))


# Remove file from disk using its stored URL
def delete_file(image_url: str | None) -> None:
    if not image_url:
        return

    parsed_path = urlparse(image_url).path
    filename = unquote(os.path.basename(parsed_path))
    if not filename:
        return

    file_path = os.path.join(UPLOAD_DIR, filename)
    if os.path.isfile(file_path):
        os.remove(file_path)


# Login API
@app.post("/login")
def login():
    return {"access_token": create_token({"user": "admin"}), "token_type": "bearer"}


# Home
@app.get("/")
def home():
    return {"message": "Blog API Started"}


# Read All Blog
@app.get("/blogs")
def get_blogs(
    page: int = 1,
    limit: int = 5,
    search: str = Query(default=""),
    db: Session = Depends(get_db),
):
    query = db.query(models.Blog)
    if search:
        query = query.filter(models.Blog.title.ilike(f"%{search}%"))

    total = query.count()
    start = (page - 1) * limit
    blogs = query.offset(start).limit(limit).all()

    return {"page": page, "limit": limit, "total": total, "data": blogs}


@app.get("/blogs/{id}", response_model=schemas.BlogResponse)
def get_blog(id: int, db: Session = Depends(get_db)):
    blog = db.query(models.Blog).filter(models.Blog.id == id).first()
    if not blog:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Blog not found"
        )
    return blog


# Create Blog (POST) (Protected)
@app.post("/blogs", response_model=schemas.BlogResponse)
def create_blog(
    request: Request,
    blog: schemas.BlogCreate = Depends(schemas.BlogCreate.as_form),
    db: Session = Depends(get_db),
    user=Depends(verify_token),
):
    if not blog.title or not blog.content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Title and content are required",
        )

    image_url = (
        save_file(blog.image, request) if blog.image and blog.image.filename else None
    )

    new_blog = models.Blog(title=blog.title, content=blog.content, image=image_url)
    db.add(new_blog)
    db.commit()
    db.refresh(new_blog)
    return new_blog


# Full Replace Blog (PUT) (Protected)
@app.put("/blogs/{id}", response_model=schemas.BlogResponse)
def update_blog(
    id: int,
    request: Request,
    blog_update: schemas.BlogCreate = Depends(schemas.BlogCreate.as_form),
    db: Session = Depends(get_db),
    user=Depends(verify_token),
):
    if not blog_update.title or not blog_update.content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Title and content are required for PUT",
        )

    blog = db.query(models.Blog).filter(models.Blog.id == id).first()
    if not blog:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Blog not found"
        )

    delete_file(blog.image)

    blog.title = blog_update.title
    blog.content = blog_update.content
    blog.image = (
        save_file(blog_update.image, request)
        if blog_update.image and blog_update.image.filename
        else None
    )

    db.commit()
    db.refresh(blog)
    return blog


# Partial Update Blog (PATCH) (Protected)
@app.patch("/blogs/{id}", response_model=schemas.BlogResponse)
def patch_blog(
    id: int,
    request: Request,
    blog_update: schemas.BlogCreate = Depends(schemas.BlogCreate.as_form),
    db: Session = Depends(get_db),
    user=Depends(verify_token),
):
    blog = db.query(models.Blog).filter(models.Blog.id == id).first()
    if not blog:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Blog not found"
        )

    if blog_update.title is not None:
        blog.title = blog_update.title

    if blog_update.content is not None:
        blog.content = blog_update.content

    if blog_update.image and blog_update.image.filename:
        delete_file(blog.image)
        blog.image = save_file(blog_update.image, request)

    db.commit()
    db.refresh(blog)
    return blog


# Delete Blog (DELETE) (Protected)
@app.delete("/blogs/{id}")
def delete_blog(id: int, db: Session = Depends(get_db), user=Depends(verify_token)):
    blog = db.query(models.Blog).filter(models.Blog.id == id).first()
    if not blog:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Blog not found"
        )

    delete_file(blog.image)
    db.delete(blog)
    db.commit()
    return {"message": "Blog deleted successfully"}
