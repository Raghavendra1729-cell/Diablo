create table repos (
    id serial primary key,
    full_name text unique not null,
    default_branch text not null default 'main',
    include_paths text[],
    enabled bool not null default true,
    indexed_sha text,
    indexed_at timestamptz,
    status text not null default 'pending',
    last_error text
);

create table webhook_events (
    id bigserial primary key,
    delivery_id text unique not null,
    event text not null,
    repo_full_name text,
    received_at timestamptz not null default now()
);

create table index_jobs (
    id bigserial primary key,
    repo_id int not null references repos(id),
    kind text not null,
    before_sha text,
    after_sha text not null,
    forced bool not null default false,
    status text not null default 'queued',
    attempts int not null default 0,
    run_after timestamptz not null default now(),
    locked_at timestamptz,
    error text,
    files_changed int,
    chunks_upserted int,
    chunks_deleted int,
    created_at timestamptz not null default now(),
    finished_at timestamptz
);
create index index_jobs_status_run_after on index_jobs (status, run_after);

create table traces (
    request_id text primary key,
    channel text not null,
    stages jsonb not null,
    chunks jsonb not null,
    provider text,
    fallback bool not null default false,
    first_token_ms int,
    total_ms int,
    created_at timestamptz not null default now()
);
create index traces_created_at on traces (created_at);
