from fastapi import FastAPI

app = FastAPI()


# Rate Limiter API
@app.get("/")
def home():
    return {"message": "Hello from FastAPI"}
