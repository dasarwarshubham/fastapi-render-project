# FastAPI Render Web Service

A lightweight REST API built with **FastAPI** and deployed on **Render**.

## Live Deployment

- **Base URL:** https://fastapi-render-project-8j9a.onrender.com/
- **Swagger UI Docs:** https://fastapi-render-project-8j9a.onrender.com/docs
- **ReDoc:** https://fastapi-render-project-8j9a.onrender.com/redoc

> **Note:** Free Render instances spin down after inactivity, so the first request may take ~30–50 seconds to wake up.

## Endpoints

| Method | Endpoint | Description              | Example Response                    |
| :----- | :------- | :----------------------- | :---------------------------------- |
| `GET`  | `/`      | Health / welcome message | `{"message": "Hello from FastAPI"}` |

## Run Locally

1. **Install dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

2. **Start the development server:**

   ```bash
   uvicorn main:app --reload
   ```

3. Open `http://127.0.0.1:8000` in your browser.
