## Active Deployments
- **Frontend URL**: [https://epaper-iota.vercel.app/login](https://epaper-iota.vercel.app/login)
- **Backend URL**: [https://epaper-73ta.vercel.app/](https://epaper-73ta.vercel.app/)
- **Backend Health Check**: [https://epaper-73ta.vercel.app/api/health](https://epaper-73ta.vercel.app/api/health)
- **Neon Database**: `ep-rapid-cake-b5hab6fe.c-7.us-east-2.aws.neon.tech` (Head: `0019_mt6_auto_open_drafts`, 9,504 Questions seeded)

---

## Environment Variables Setup in Vercel

### 1. Backend Project Settings (`epaper-73ta`)
In Vercel -> Your Backend Project -> **Settings** -> **Environment Variables**, ensure the following keys are present (or copy from [backend/.env.vercel](file:///backend/.env.vercel)):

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

APP_BASE_URL=https://epaper-73ta.vercel.app
CORS_ORIGINS=https://epaper-iota.vercel.app,http://localhost:3000,*
LOG_LEVEL=INFO
MAIL_ADAPTER=log
AI_PROVIDER=offline
```

*Note: Whenever you modify Backend Environment Variables on Vercel, trigger a **Redeploy** (Deployments tab -> ⋯ -> Redeploy).*

---

### 2. Frontend Project Settings (`epaper-iota`)
In Vercel -> Your Frontend Project -> **Settings** -> **Environment Variables**, add the following keys (or copy from [frontend/.env.vercel](file:///frontend/.env.vercel)):

```env
NEXT_PUBLIC_API_URL=https://epaper-73ta.vercel.app
BACKEND_URL=https://epaper-73ta.vercel.app
```

> **Crucial Note for Next.js**:
> `NEXT_PUBLIC_*` environment variables are baked into the client-side JavaScript bundle during the build phase (`next build`). Whenever you set or modify `NEXT_PUBLIC_API_URL`, you **must trigger a Redeploy** (Deployments tab -> ⋯ -> Redeploy) without cache so the new API URL is compiled into the site.

---

## Seed Accounts for Testing
| Role | Email | Password | Landing Page |
|---|---|---|---|
| Super Admin | `super@paperdesk.pk` | `PaperDeskSuperAdmin2026!` | `/super` |
| School Admin | `principal@school.pk` | `SchoolPrincipal2026!` | `/admin` |
| Teacher | `teacher@school.pk` | `TeacherSecret2026!` | `/dashboard` |
| Student | `student@school.pk` | `StudentSecret2026!` | `/dashboard` |

