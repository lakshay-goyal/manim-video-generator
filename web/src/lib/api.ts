import { refreshSession } from './auth';
import type { AppConfig, Chat, ChatSummary, CodeEdit, Message, Options, RenderState, Thought } from './types';

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError('Could not reach the server. Check that it is running.', 0);
  }
  if (!response.ok) {
    if (response.status === 401) refreshSession(); // the page then asks to sign in
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const detail = typeof body?.detail === 'string' ? body.detail : null;
    throw new ApiError(detail ?? `The server answered with error ${response.status}.`, response.status);
  }
  return response;
}

async function json<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await request(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return (await response.json()) as T;
}

export const api = {
  config: () => json<AppConfig>('/config'),
  chats: async () => (await json<{ chats: ChatSummary[] }>('/chats')).chats,
  chat: (id: string) => json<Chat>(`/chats/${id}`),
  createChat: (text: string, options: Options) => json<Chat>('/chats', 'POST', { text, options }),
  /** `videoId` is the video on screen, which "this video" in the text refers to. */
  send: (id: string, text: string, options: Options, videoId: string | null) =>
    json<Chat>(`/chats/${id}/messages`, 'POST', { text, options, video_id: videoId }),
  /** Makes a finished video the current one again. */
  choose: (id: string, videoId: string) =>
    json<Chat>(`/chats/${id}/current`, 'POST', { video_id: videoId }),
  /** Answers the last user message again after a failure or cancellation. */
  retry: (id: string) => json<Chat>(`/chats/${id}/retry`, 'POST'),
  cancel: async (id: string) => void (await request(`/chats/${id}/cancel`, { method: 'POST' })),
  rename: (id: string, title: string) => json<ChatSummary>(`/chats/${id}`, 'PATCH', { title }),
  remove: async (id: string) => void (await request(`/chats/${id}`, { method: 'DELETE' })),
  /** Has a finished video rendered, unless it is, and tells how far it is. */
  render: (videoId: string) => json<RenderState>(`/videos/${videoId}/render`, 'POST'),
  sceneCode: async (videoId: string, scene: number) =>
    (await request(`/videos/${videoId}/scenes/${scene}/code`)).text(),
};

/** The video, its download and its captions exist while `render` says 'ready'. */
export const videoUrl = (id: string) => `/api/videos/${id}/video`;
export const downloadUrl = (id: string) => `/api/videos/${id}/video?download=1`;
export const captionsUrl = (id: string) => `/api/videos/${id}/captions`;
export const thumbnailUrl = (id: string) => `/api/videos/${id}/thumbnail`;

/**
 * Live updates of one chat. `chat` is sent on every (re)connect and when messages were added or
 * removed; `message` replaces the message with the same id; `code` changes code that is being
 * written; `thought` replaces what the model is thinking. EventSource reconnects by itself.
 */
export function subscribe(
  id: string,
  on: {
    chat: (chat: Chat) => void;
    message: (message: Message) => void;
    code: (edit: CodeEdit) => void;
    thought: (thought: Thought) => void;
    state: (live: boolean) => void;
  },
): () => void {
  const source = new EventSource(`/api/chats/${id}/events`);
  source.addEventListener('chat', (e) => on.chat(JSON.parse(e.data) as Chat));
  source.addEventListener('message', (e) => on.message(JSON.parse(e.data) as Message));
  source.addEventListener('code', (e) => on.code(JSON.parse(e.data) as CodeEdit));
  source.addEventListener('thought', (e) => on.thought(JSON.parse(e.data) as Thought));
  source.onopen = () => on.state(true);
  source.onerror = () => on.state(false);
  return () => source.close();
}
