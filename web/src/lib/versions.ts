import type { Chat, Message, Video } from './types';

export type Version = {
  video: Video;
  /** From 1, in the order they were made. */
  number: number;
  /** The user's own words that led to it. */
  asked: string;
};

/** The first version of the lesson that a video belongs to. */
function rootOf(video: Video, byId: Map<string, Video>): Video {
  let at = video;
  // Each version is made from an earlier one, so this ends.
  for (let next; at.based_on && (next = byId.get(at.based_on)); ) at = next;
  return at;
}

/** The videos of a chat as lessons, each with its finished versions, oldest first. */
export function lessonsOf(messages: Message[]): Version[][] {
  const byId = new Map(messages.flatMap((m) => (m.video ? [[m.video.id, m.video] as const] : [])));
  const lessons = new Map<string, Version[]>();
  messages.forEach((m, i) => {
    if (m.video?.status !== 'done') return;
    const root = rootOf(m.video, byId).id;
    const versions = lessons.get(root) ?? [];
    versions.push({ video: m.video, number: versions.length + 1, asked: messages[i - 1]?.text ?? '' });
    lessons.set(root, versions);
  });
  return [...lessons.values()];
}

/** What to show when the user has not chosen a video: work in progress, else the current one. */
export function defaultVideo(chat: Chat): Video | undefined {
  const videos = chat.messages.flatMap((m) => m.video ?? []);
  const newest = videos.at(-1);
  const making = newest?.status === 'queued' || newest?.status === 'running';
  if (making) return newest;
  const done = videos.filter((v) => v.status === 'done');
  // The trouble with a change is told in the chat; here the version before it stays.
  if (newest && newest.status !== 'done' && !newest.based_on && newest === chat.messages.at(-1)?.video) {
    return newest;
  }
  return done.find((v) => v.id === chat.current_video) ?? done.at(-1) ?? newest;
}
