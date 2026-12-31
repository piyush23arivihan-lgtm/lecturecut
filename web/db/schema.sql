-- lecturecut web. Apply (safe to re-run): npm run db:schema
create extension if not exists pgcrypto;

-- Team members who can sign in with email + password.
-- Manage with: node scripts/user.mjs add|reset|disable|enable|list
create table if not exists users (
  email            text primary key,               -- stored lower-case
  name             text,
  password_hash    text not null,                  -- scrypt$N$r$p$salt$hash
  active           boolean not null default true,
  failed_attempts  int not null default 0,
  locked_until     timestamptz,
  last_login_at    timestamptz,
  created_at       timestamptz not null default now()
);

-- One row per lecture.
create table if not exists lectures (
  id            uuid primary key default gen_random_uuid(),
  name          text not null,
  owner_email   text not null,
  status        text not null default 'uploading'
                check (status in ('uploading', 'queued', 'running', 'done', 'failed')),
  options       jsonb not null default '{}'::jsonb,   -- per-lecture tuning from the form
  parts         jsonb not null default '[]'::jsonb,   -- S3 keys, in play order
  progress      jsonb,                                -- last pipeline event
  summary       jsonb,                                -- CutPlan.summary()
  outputs       jsonb,                                -- kind -> S3 key
  error         text,
  worker        text,
  attempts      int not null default 0,
  claimed_at    timestamptz,
  heartbeat_at  timestamptz,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);

-- Added later; safe to re-run on an existing database.
alter table lectures add column if not exists subject text;

-- Admins add users and other admins in the app (/admin/users).
-- First admin: npm run user -- admin you@company.com
alter table users add column if not exists role text not null default 'user';
alter table users drop constraint if exists users_role_check;
alter table users add constraint users_role_check check (role in ('user', 'admin'));
alter table users add column if not exists created_by text;

-- Two-step processing: 'analyse' finds cut candidates (status ends at 'review'),
-- the user approves or rejects each one, then 'render' cuts only the approved spans.
alter table lectures add column if not exists job text not null default 'analyse';
alter table lectures add column if not exists decisions jsonb not null default '{}'::jsonb;  -- candidate id -> approve | reject
alter table lectures add column if not exists render_cuts jsonb;                            -- [[start, end], ...] sent to the worker
alter table lectures drop constraint if exists lectures_status_check;
alter table lectures add constraint lectures_status_check
  check (status in ('uploading', 'queued', 'running', 'review', 'done', 'failed'));
-- What the worker did, newest last (stage events and log lines; capped at 300 by the app).
alter table lectures add column if not exists log jsonb not null default '[]'::jsonb;
alter table lectures drop constraint if exists lectures_job_check;
alter table lectures add constraint lectures_job_check check (job in ('analyse', 'render'));

create index if not exists lectures_subject_created on lectures (subject, created_at desc);
create index if not exists lectures_status_created on lectures (status, created_at);
create index if not exists lectures_owner_created on lectures (owner_email, created_at desc);
