# Library System (IM2 – Phase 2: Book Borrowing and Returns)

Web-based book catalog and borrowing management for the school library.
Built with **Django (templates)** and **PostgreSQL / Supabase**.

## Deployment

**Live site:** https://librarysystem-adlawan-g8.onrender.com

The public site is served over HTTPS by [Render](https://render.com) from the `main` branch. It uses the Supabase PostgreSQL database, Gunicorn, and WhiteNoise. `DEBUG` is false, so unknown addresses show the custom 404 page. The free instance may take a short time to wake up after it has been idle.

### Test accounts
| Username | Role | Password |
|---|---|---|
| `librarian` | Librarian (also Django admin) | `ChangeMe#2026` |
| `assistant` | Library assistant | `ChangeMe#2026` |
| `maria` | Member (student) | `ChangeMe#2026` |

### Deployment steps
1. Push `main` to GitHub. Render deploys that branch.
2. Create a Render web service from `render.yaml` (Blueprint), or create a Python web service with:
   - Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
   - Pre-deploy command: `python manage.py migrate && python manage.py seed_staff`
   - Start command: `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 1 --timeout 120`
3. Set these environment variables on Render. Do not commit them.
   - `DEBUG` = `False`
   - `SECRET_KEY` = a long random string
   - `DATABASE_URL` = the Supabase session pooler URI (`postgres.<project-ref>` on port `5432`, with `sslmode=require`)
   - `ALLOWED_HOSTS` = `.onrender.com,localhost,127.0.0.1`
   - `CSRF_TRUSTED_ORIGINS` = `https://librarysystem-adlawan-g8.onrender.com`
4. Deploy. Render runs `collectstatic`, applies migrations, and seeds the test accounts and sample book if they are missing.
5. Open the live site, sign in with a test account, and open a missing address such as `/no-such-page/` to confirm the custom 404 page.

## Core feature: book borrowing and returns
- Members search the catalog, submit requests, and view only their own pending requests, checkouts, and history.
- A Librarian reviews requests, issues available copies, declines requests, and records returns.
- Requests and checkouts count toward the member's role-based loan limit. Students and campus staff may hold 3 books for 7 days; faculty may hold 5 books for 14 days.
- Inventory availability, duplicate active requests, due dates, and member limits are checked on the server. Issue and return records include timestamps and staff actors.
- Members can cancel pending requests. Books with loan history cannot be deleted, and total copies cannot be reduced below the number currently checked out.
- Librarians and assistants create, search, update, and remove catalog records. The catalog searches by title, author, category, and ISBN; ISBN-10/13 and publication year are validated.
- `Book` and `Loan` tables are persisted through migrations and linked to their creator, borrowing member, and staff who issue or receive a return.

## Standard account features
- **Registration** with validation (required fields, valid + unique email/username, matching passwords, Django password rules). Passwords are hashed by Django.
- **Login / logout** with clear errors, login by username *or* email, 15-minute lockout after 5 failed attempts (SDD BR-03), disabled accounts blocked (BR-02). Logout is a POST.
- **Role-based dashboards** – `Librarian`, `Library assistant`, `Member`. Each role has its own dashboard, navigation, and URL. Opening another role's URL returns a 403 page; logged-out users are sent to login.
- **Profile** – view and edit your own details (name, email, contact number, school ID, member type, photo), plus change password. There is no user id in the profile URLs, so a user can only reach their own record.

### Roles and the SDD
The SDD says borrowers do not log in. This assignment requires registration and role dashboards, so **Member** is a self-registered role for students, faculty, and campus staff. **Librarian** and **Library assistant** are staff roles that cannot be self-registered; the Librarian creates them. Loan limits use the member type stored on the Member account.

## Setup

Requires Python 3.10 or newer (Django 5.2).

```bash
git clone https://github.com/danieladlawan/LibrarySystem-AdlawanJoseDanielG8.git
cd LibrarySystem-AdlawanJoseDanielG8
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
- **Supabase:** Project Settings → Database → Connection string → URI. Use the session pooler on port `5432` and keep `?sslmode=require`. Do not use the transaction pooler on port `6543`; Django migrations need a session connection. Never commit `.env`.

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
python manage.py test
```
This runs every test in the project, including registration, login, catalog, and borrowing. The core borrowing tests cover a valid request, rejected input, login required, and a member blocked from another member's request.

Django creates and drops a temporary `test_<dbname>` database. When `DATABASE_URL` uses the Supabase session pooler (`postgres.<project-ref>` on `pooler.supabase.com`), `manage.py test` switches to the direct host `db.<project-ref>.supabase.co` for that run only. The app itself keeps using the pooler. The database role needs permission to create a database. Set `DEBUG=False` in `.env` before a demonstration so unknown addresses show `templates/404.html` and unexpected errors show `templates/500.html`.

### Try the borrowing flow
1. Sign in as a Librarian or Assistant and add a book with at least one copy.
2. Register a Member account and choose its member type in the profile.
3. Sign in as the Member, search the catalog, and submit a request.
4. Sign in as the Librarian, issue the request, then record its return from Borrowing & returns.
5. Sign back in as the Member to view its status and due date.

## Structure
```
config/          settings (env-driven), root URLs
accounts/        custom User, Book, Loan models; forms, role-protected views, migrations, tests
templates/       base + public/app layouts, auth, profile, catalog, loans, role dashboards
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
| `/catalog/books/` | logged-in catalog search; catalog CRUD is staff-only |
| `/loans/` | member's own loans or all loans for the Librarian |
| `/profile/`, `/profile/edit/`, `/profile/password/` | logged in, own record |
