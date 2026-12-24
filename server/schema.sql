-- Applied at every start, so each statement must be safe to repeat.

CREATE TABLE IF NOT EXISTS chats (
    id         uuid PRIMARY KEY,
    title      text NOT NULL,
    options    jsonb NOT NULL,  -- level, length, quality and voice last chosen
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id         uuid PRIMARY KEY,
    chat_id    uuid NOT NULL REFERENCES chats ON DELETE CASCADE,
    position   integer NOT NULL,
    role       text NOT NULL,
    text       text NOT NULL,
    status     text NOT NULL,
    error      text,
    created_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_by_chat ON messages (chat_id, position);

CREATE TABLE IF NOT EXISTS videos (
    id             uuid PRIMARY KEY,
    message_id     uuid NOT NULL UNIQUE REFERENCES messages ON DELETE CASCADE,
    status         text NOT NULL,
    topic          text NOT NULL,
    level          text NOT NULL,
    minutes        double precision NOT NULL,
    quality        text NOT NULL,
    voice          text NOT NULL,
    stage          text NOT NULL,
    title          text,
    objectives     jsonb NOT NULL,
    scenes         jsonb NOT NULL,  -- title, goal, narration, start and state of each scene
    log            jsonb NOT NULL,
    created_at     timestamptz NOT NULL,
    started_at     timestamptz,
    finished_at    timestamptz,
    duration       double precision,
    error          text,
    -- Where the files are in R2 or the storage container; null until the video is finished.
    video_path     text,
    captions_path  text,
    thumbnail_path text
);

-- Versions of a video.
ALTER TABLE chats ADD COLUMN IF NOT EXISTS current_video uuid;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS video_id uuid;  -- on screen when it was sent
ALTER TABLE videos ADD COLUMN IF NOT EXISTS based_on uuid;  -- the version it was made from
ALTER TABLE videos ADD COLUMN IF NOT EXISTS change text;  -- what was asked for
ALTER TABLE videos ADD COLUMN IF NOT EXISTS summary text;  -- what is different
