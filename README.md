# Library System (IM2 – Phase 1: Account Feature)

Web-based book search and borrowing management for the school library.
Built with **Django (templates)** and **PostgreSQL / Supabase**.

## What this phase includes
- **Registration** with validation (required fields, valid + unique email/username, matching passwords, Django password rules). Passwords are hashed by Django.
- **Login / logout** with clear errors, login by username *or* email, 15-minute lockout after 5 failed attempts (SDD BR-03), disabled accounts blocked (BR-02). Logout is a POST.
- **Role-based dashboards** – `Librarian`, `Library assistant`, `Member`. Each role has its own dashboard, navigation, and URL. Opening another role's URL returns a 403 page; logged-out users are sent to login.
- **Profile** – view and edit your own details (name, email, contact number, school ID, member type, photo), plus change password. There is no user id in the profile URLs, so a user can only reach their own record.

### Roles and the SDD
The SDD says borrowers do not log in. This assignment requires registration and role dashboards, so **Member** is a self-registered role for students, faculty, and campus staff. **Librarian** and **Library assistant** are staff roles that cannot be self-registered; the Librarian creates them. Phase 2 will link a `Member` login to the `member` / `member_type` tables from the SDD.

## Setup

```bash
git clone <your-repo-url> && cd <repo-folder>
python -m venv venv
venv\Scripts\activate          # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt

cp .env.example .env           # Windows: copy .env.example .env  -> then edit .env
python manage.py migrate
python manage.py seed_staff    # demo Librarian + Assistant (dev only)
python manage.py runserver
```

Open http://127.0.0.1:8000/

### Database
`DATABASE_URL` in `.env` must be PostgreSQL (the app refuses to start otherwise; there is no SQLite fallback).
- **Local PostgreSQL:** create a database (`CREATE DATABASE library_db;`) and use `postgres://user:password@localhost:5432/library_db`.
- **Supabase:** Project Settings → Database → Connection string → URI. Keep `?sslmode=require`.

### Demo accounts (after `seed_staff`)
| Username | Role | Password |
|---|---|---|
| `librarian` | Librarian (also Django admin) | `ChangeMe#2026` |
| `assistant` | Library assistant | `ChangeMe#2026` |

Members register at `/register/`. Use `python manage.py seed_staff --password "YourOwn#Pass1"` to pick another password. **Change these before any real use.**

New staff accounts: log in as `librarian`, open `/admin/` → Users → Add, and choose the role.
`python manage.py createsuperuser` also creates a Librarian.

### Tests
```bash
python manage.py test accounts
```
The test runner creates and drops a temporary `test_<dbname>` database, so your PostgreSQL user needs the `CREATEDB` privilege (on Supabase, run tests against a local Postgres instead).

## Structure
```
config/          settings (env-driven), root URLs
accounts/        custom User model (role, profile, lockout), forms, views, role_required decorator, tests
templates/       base + public/app layouts, auth, profile, one dashboard per role
static/css/      app.css
```

## URLs
| URL | Access |
|---|---|
| `/` | public (logged-in users are sent to their dashboard) |
| `/register/`, `/login/` | public |
| `/logout/` | POST, logged in |
| `/dashboard/` | routes to your role's dashboard |
| `/dashboard/librarian/` `/assistant/` `/member/` | that role only |
| `/profile/`, `/profile/edit/`, `/profile/password/` | logged in, own record |
