// Mirrors server/schemas.py; change both together.

export type Level =
  | 'child (about 10)'
  | 'curious beginner'
  | 'high school'
  | 'undergraduate'
  | 'expert';

export type Options = {
  level: Level;
  /** null: the tutor picks a length */
  minutes: number | null;
  quality: string;
  voice: string;
};

export type Scene = {
  title: string;
  goal: string;
  beats: { narration: string; key_phrase: string }[];
  /** Seconds into the video: estimated while it is made, measured once it is done. */
  start: number;
  /** A draft is still being planned: its text can be unfinished, and more scenes can follow. */
  state: 'draft' | 'waiting' | 'working' | 'done' | 'simplified';
  /** The model is writing it right now: its text in a draft, else its code. */
  writing: boolean;
  /** What its agent is doing now. */
  detail: string;
  /** In a changed version: what happened to the scene. */
  change: 'kept' | 'changed' | 'new' | null;
};

/** What changed in the code of a scene since the last event of the same stream. */
export type CodeEdit = {
  video_id: string;
  /** From 0. */
  scene: number;
  at: number;
  /** How many characters go; null replaces everything there is. */
  remove: number | null;
  /** What comes in their place. */
  text: string;
};

/** What the model is thinking at the moment. */
export type Thought = {
  video_id: string;
  /** From 0; null while the lesson is planned. */
  scene: number | null;
  /** Replaces the one before; empty when it has stopped thinking. */
  text: string;
};

/** Code that is being written. `cursor` is where it changed last, `since` when its first part came. */
export type LiveCode = { text: string; cursor: number; since: number };

export type VideoStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled';

export type Video = {
  id: string;
  status: VideoStatus;
  topic: string;
  level: string;
  minutes: number;
  quality: string;
  voice: string;
  stage: string;
  /** Known once the lesson is planned. */
  title: string | null;
  /** A later version of a video names the one it was made from. */
  based_on: string | null;
  /** What was asked for. */
  change: string | null;
  /** What is different, known once the change is planned. */
  summary: string | null;
  objectives: string[];
  scenes: Scene[];
  log: string[];
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  /** Seconds of finished video. */
  duration: number | null;
  error: string | null;
};

/** Videos are not stored. A finished one is rendered from its code when someone watches it. */
export type RenderState = {
  status: 'waiting' | 'rendering' | 'ready' | 'failed';
  scenes_ready: number;
  error: string | null;
};

export type Message = {
  id: string;
  role: 'user' | 'assistant';
  /** Markdown for the assistant. */
  text: string;
  /** Status of the text only; `video` has its own. */
  status: 'streaming' | 'done' | 'failed';
  /**
   * Why it failed. With status 'done' it is only a notice, such as "not saved yet", that goes away
   * by itself.
   */
  error: string | null;
  video: Video | null;
  /** Of a user's message: the video on screen when it was sent. */
  video_id: string | null;
  created_at: number;
};

export type Chat = {
  id: string;
  user_id: string;
  title: string;
  created_at: number;
  updated_at: number;
  options: Options;
  /** Shown first, and the one that changes start from. */
  current_video: string | null;
  messages: Message[];
};

export type ChatSummary = {
  id: string;
  title: string;
  created_at: number;
  updated_at: number;
  busy: boolean;
  /** The current video. */
  video_id: string | null;
  video_count: number;
  duration: number | null;
};

export type Choice = { value: string; label: string };

export type Provider = 'google' | 'github';

export type AppConfig = {
  /** Why videos cannot be made right now, e.g. a missing API key. */
  problem: string | null;
  levels: Choice[];
  qualities: Choice[];
  voices: Choice[];
  /** To sign in with, beside email and password. */
  providers: Provider[];
  defaults: Options;
};
