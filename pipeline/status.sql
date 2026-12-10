CREATE SCHEMA IF NOT EXISTS factory;

CREATE TABLE IF NOT EXISTS factory.items (
  id          text PRIMARY KEY,
  type        text NOT NULL,
  title       text NOT NULL,
  stage       text NOT NULL,
  state       text NOT NULL DEFAULT 'running',   -- running, waiting, interrupted, done, failed, stopped
  question    text,                               -- set when waiting on you
  priority    int  NOT NULL DEFAULT 3,
  rounds      int  NOT NULL DEFAULT 0,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS factory.runs (
  id                    bigserial PRIMARY KEY,
  item_id               text NOT NULL,
  agent                 text NOT NULL,
  model                 text NOT NULL,
  instructions_version  text NOT NULL,
  status                text NOT NULL,
  input_tokens          int,
  output_tokens         int,
  cache_tokens          int,
  cost_usd              numeric(10,4),
  turns                 int,
  denials               int,
  started_at            timestamptz NOT NULL,
  ended_at              timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS factory.handoffs (
  id          bigserial PRIMARY KEY,
  item_id     text NOT NULL REFERENCES factory.items(id),
  from_agent  text NOT NULL,
  to_agent    text NOT NULL,
  verdict     text,
  file        text,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS factory.feedback (
  id          bigserial PRIMARY KEY,
  handoff_id  bigint NOT NULL REFERENCES factory.handoffs(id),
  rating      int,
  note        text,
  signal      text,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- Step 4.1: the GitHub board mirrors these.
ALTER TABLE factory.items    ADD COLUMN IF NOT EXISTS issue int;
ALTER TABLE factory.items    ADD COLUMN IF NOT EXISTS card text;
ALTER TABLE factory.handoffs ADD COLUMN IF NOT EXISTS comment_id bigint;
CREATE UNIQUE INDEX IF NOT EXISTS feedback_once ON factory.feedback (handoff_id, signal);
ALTER TABLE factory.items ADD COLUMN IF NOT EXISTS answered_comment bigint;
ALTER TABLE factory.items ADD COLUMN IF NOT EXISTS pid int;  -- the process running it
ALTER TABLE factory.items ADD COLUMN IF NOT EXISTS host text;  -- the machine that process is on
ALTER TABLE factory.items ADD COLUMN IF NOT EXISTS owner text;    -- whose factory runs it (git email)
ALTER TABLE factory.items ADD COLUMN IF NOT EXISTS project text;  -- several projects can share one database
ALTER TABLE factory.handoffs ADD COLUMN IF NOT EXISTS summary text;  -- a few lines, so teammates see progress  -- last /answer used
ALTER TABLE factory.items ADD COLUMN IF NOT EXISTS step text;              -- the agent working now, e.g. builder-r2
ALTER TABLE factory.items ADD COLUMN IF NOT EXISTS step_since timestamptz;  -- when it started
CREATE UNIQUE INDEX IF NOT EXISTS items_issue_once ON factory.items (issue);  -- one item per board issue
CREATE TABLE IF NOT EXISTS factory.people (  -- names for owners' git emails, so the dashboard shows people
  email   text PRIMARY KEY,
  name    text,
  github  text,
  seen_at timestamptz NOT NULL DEFAULT now()
);
