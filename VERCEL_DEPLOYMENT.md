# Deploying PaperDesk on Vercel with Neon DB

This repository is pre-configured for seamless split deployment on **Vercel** with a **Neon PostgreSQL** database.

---

## Neon Database Status
- **Host**: `ep-rapid-cake-b5hab6fe.c-7.us-east-2.aws.neon.tech`
- **Database**: `neondb`
- **Schema Status**: Fully migrated to Alembic Head (`0019_mt6_auto_open_drafts`)
- **Seeded Data**:
  - Super Admin: `super@paperdesk.pk` / `PaperDeskSuperAdmin2026!`
  - School Admin: `principal@school.pk` / `SchoolPrincipal2026!`
  - Teacher: `teacher@school.pk` / `TeacherSecret2026!`
  - Student: `student@school.pk` / `StudentSecret2026!`
  - 9,504 Questions & 7,230 Options

---

## Step 1: Deploy Backend to Vercel

1. Log into your [Vercel Dashboard](https://vercel.com).
2. Click **Add New...** -> **Project**.
3. Import the GitHub repository: `https://github.com/ShahabLogic/epaper.git`.
4. In the Project Configuration:
   - **Project Name**: e.g. `epaper-backend`
   - **Framework Preset**: Other (automatically detected as FastAPI / Python)
   - **Root Directory**: Click `Edit` and select `backend`
5. Expand **Environment Variables** and paste the following (or copy from `backend/.env.vercel`):
   ```env
   APP_ENV=production
   DATABASE_URL=postgresql://neondb_owner:npg_MVd7ojaG6NDi@ep-rapid-cake-b5hab6fe-pooler.c-7.us-east-2.aws.neon.tech/neondb?sslmode=require
   ALEMBIC_DATABASE_URL=postgresql://neondb_owner:npg_MVd7ojaG6NDi@ep-rapid-cake-b5hab6fe.c-7.us-east-2.aws.neon.tech/neondb?sslmode=require
   JWT_SECRET=r6DyTxhlH0m6o1iJlOS9Im6b5qWC-8IQWvT1d8eG8IhWH3K1dfmCy3oFlqXJycci
   JWT_EXPIRE_MINUTES=480
   INVITE_EXPIRE_HOURS=72
   SUPER_ADMIN_EMAIL=super@paperdesk.pk
   SUPER_ADMIN_PASSWORD=PaperDeskSuperAdmin2026!
   SCHOOL_ADMIN_EMAIL=principal@school.pk
   SCHOOL_ADMIN_PASSWORD=SchoolPrincipal2026!
   SLICE1_TEACHER_EMAIL=teacher@school.pk
   SLICE1_TEACHER_PASSWORD=TeacherSecret2026!
   STUDENT_EMAIL=student@school.pk
   STUDENT_PASSWORD=StudentSecret2026!
   OTHER_TEACHER_EMAIL=teacher@second.pk
   OTHER_TEACHER_PASSWORD=OtherTeacherSecret2026!
   CORS_ORIGINS=*
   LOG_LEVEL=INFO
   MAIL_ADAPTER=log
   AI_PROVIDER=offline
   ```
6. Click **Deploy**.
7. Once deployed, copy your backend URL (e.g., `https://epaper-backend.vercel.app`).
   Verify by opening `https://epaper-backend.vercel.app/api/health` in your browser. You will see:
   ```json
   {"status":"ok","database":"ok","dialect":"postgresql","schema_current":true}
   ```

---

## Step 2: Deploy Frontend to Vercel

1. In the Vercel Dashboard, click **Add New...** -> **Project**.
2. Import the same repository: `https://github.com/ShahabLogic/epaper.git`.
3. In the Project Configuration:
   - **Project Name**: e.g. `epaper-frontend`
   - **Framework Preset**: Next.js (automatically detected)
   - **Root Directory**: Click `Edit` and select `frontend`
4. Expand **Environment Variables** and add:
   - `NEXT_PUBLIC_API_URL` = `https://your-backend-project.vercel.app` (your backend URL from Step 1, without trailing slash)
   - `BACKEND_URL` = `https://your-backend-project.vercel.app`
5. Click **Deploy**.
6. When deployment finishes, open your frontend site and sign in with any of the seeded accounts above!
