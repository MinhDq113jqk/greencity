export const ASSISTANT_STORAGE_KEY = 'greencity.assistant.v1';
export const ASSISTANT_ACCOUNT_CLEARED_EVENT = 'greencity:assistant-account-history-cleared';
export const MAX_QUESTION_LENGTH = 2000;

export function assistantAccountClearSignalKey(accountId) {
  return typeof accountId === 'string' && accountId
    ? `${ASSISTANT_STORAGE_KEY}.clear:${accountId}`
    : null;
}

export function createConversation(id = crypto.randomUUID(), now = Date.now()) {
  return { id, title: 'Cuộc trò chuyện mới', createdAt: now, updatedAt: now, draft: '', messages: [] };
}

export function createAssistantState(conversation = createConversation()) {
  return { version: 1, activeId: conversation.id, conversations: [conversation] };
}

export function assistantReducer(state, action) {
  if (action.type === 'clear') return action.state;
  if (action.type === 'new') {
    const active = state.conversations.find(item => item.id === state.activeId);
    if (!active.messages.length && !active.draft.trim()) return state;
    return { ...state, activeId: action.conversation.id, conversations: [action.conversation, ...state.conversations] };
  }
  if (action.type === 'select') {
    return state.conversations.some(item => item.id === action.id) ? { ...state, activeId: action.id } : state;
  }
  return {
    ...state,
    conversations: state.conversations.map(conversation => {
      if (conversation.id !== action.conversationId) return conversation;
      if (action.type === 'draft') return { ...conversation, draft: action.text };
      if (action.type === 'send') {
        if (conversation.messages.some(message => message.status === 'pending')) return conversation;
        return {
          ...conversation, draft: '', updatedAt: action.now,
          title: conversation.messages.length ? conversation.title : action.user.text.slice(0, 64),
          messages: [...conversation.messages, action.user, action.assistant],
        };
      }
      if (action.type === 'retry') {
        if (conversation.messages.some(message => message.status === 'pending')) return conversation;
        return { ...conversation, updatedAt: action.now, messages: conversation.messages.map(message =>
          message.id === action.messageId && message.status === 'error'
            ? { ...message, status: 'pending', error: '', attempt: message.attempt + 1 }
            : message) };
      }
      if (action.type === 'stream') {
        return {
          ...conversation,
          messages: conversation.messages.map(message =>
            message.id === action.messageId && message.status === 'pending'
              ? {
                  ...message,
                  ...(typeof action.streamStep === 'string' ? { streamStep: action.streamStep } : {}),
                  ...(typeof action.appendText === 'string' ? { streamText: `${message.streamText || ''}${action.appendText}` } : {}),
                  ...(Array.isArray(action.streamCards) ? { streamCards: action.streamCards } : {}),
                }
              : message),
        };
      }
      if (action.type === 'update_meta') {
        return {
          ...conversation,
          updatedAt: action.now || conversation.updatedAt,
          ...(typeof action.backendConversationId === 'string' && action.backendConversationId
            ? { backendConversationId: action.backendConversationId }
            : {}),
          ...(Number.isInteger(action.backendConversationVersion) && action.backendConversationVersion >= 1
            ? { backendConversationVersion: action.backendConversationVersion }
            : {}),
          messages: conversation.messages.map(message =>
            message.id === action.messageId && message.status === 'complete'
              ? { ...message, meta: { ...(message.meta || {}), ...(action.meta || {}) } }
              : message),
        };
      }
      if (action.type === 'resolve' || action.type === 'reject') {
        const nextBackendId = action.type === 'resolve' && typeof action.meta?.backendConversationId === 'string'
          ? action.meta.backendConversationId
          : null;
        const nextBackendVer = action.type === 'resolve' && Number.isInteger(action.meta?.backendConversationVersion)
          ? action.meta.backendConversationVersion
          : null;
        const baseConv = action.resetBackendConversation
          ? (({ backendConversationId: _bid, backendConversationVersion: _bver, ...rest }) => rest)(conversation)
          : conversation;
        return {
          ...baseConv,
          updatedAt: action.now,
          ...(nextBackendId ? { backendConversationId: nextBackendId } : {}),
          ...(nextBackendVer ? { backendConversationVersion: nextBackendVer } : {}),
          messages: conversation.messages.map(message => {
            if (message.id !== action.messageId || message.status !== 'pending') return message;
            const { streamStep: _s, streamText: _t, streamCards: _c, ...cleanMessage } = message;
            return {
              ...cleanMessage,
              status: action.type === 'resolve' ? 'complete' : 'error',
              text: action.text || '',
              error: action.error || '',
              ...(action.type === 'resolve' && action.meta && typeof action.meta === 'object' ? { meta: action.meta } : {}),
            };
          }),
        };
      }
      return conversation;
    }),
  };
}

export function restoreAssistantState(raw) {
  const state = JSON.parse(raw);
  const text = value => typeof value === 'string';
  const validTime = value => Number.isFinite(value) && !Number.isNaN(new Date(value).getTime());
  if (state?.version !== 1 || !Array.isArray(state.conversations) || !state.conversations.length) throw new Error('Invalid chat history');
  const ids = new Set();
  for (const conversation of state.conversations) {
    if (!text(conversation.id) || ids.has(conversation.id) || !text(conversation.title) || !text(conversation.draft) || !validTime(conversation.createdAt) || !validTime(conversation.updatedAt) || !Array.isArray(conversation.messages)) throw new Error('Invalid conversation');
    if (conversation.backendConversationId !== undefined && !text(conversation.backendConversationId)) throw new Error('Invalid conversation');
    if (conversation.backendConversationVersion !== undefined && (!Number.isInteger(conversation.backendConversationVersion) || conversation.backendConversationVersion < 1)) throw new Error('Invalid conversation');
    ids.add(conversation.id);
    const messageIds = new Set();
    for (const message of conversation.messages) {
      if (!text(message.id) || messageIds.has(message.id) || !text(message.text) || !validTime(message.createdAt) || !['user', 'assistant'].includes(message.role) || !['complete', 'pending', 'error'].includes(message.status)) throw new Error('Invalid message');
      if (message.role === 'assistant' && (!text(message.replyTo) || !Number.isInteger(message.attempt) || message.attempt < 1)) throw new Error('Invalid reply');
      if (message.role === 'user' && message.status !== 'complete') throw new Error('Invalid user message');
      if (message.error !== undefined && !text(message.error)) throw new Error('Invalid message error');
      if (message.meta !== undefined && (typeof message.meta !== 'object' || message.meta === null || Array.isArray(message.meta))) {
        throw new Error('Invalid message meta');
      }
      messageIds.add(message.id);
    }
    for (const message of conversation.messages) {
      if (message.role === 'assistant' && !conversation.messages.some(item => item.id === message.replyTo && item.role === 'user')) throw new Error('Missing question');
    }
  }
  if (!ids.has(state.activeId)) throw new Error('Missing active conversation');
  return {
    version: 1, activeId: state.activeId,
    conversations: state.conversations.map(conversation => ({
      ...conversation,
      messages: conversation.messages.map(message => {
        const { streamStep: _s, streamText: _t, streamCards: _c, ...cleanMsg } = message;
        return cleanMsg.status === 'pending'
          ? { ...cleanMsg, status: 'error', error: 'Lần trả lời trước bị gián đoạn khi đóng hoặc tải lại ứng dụng. Chọn Gửi lại để tiếp tục.' }
          : cleanMsg;
      }),
    })),
  };
}

export function loadAssistantHistory(storage, key = ASSISTANT_STORAGE_KEY) {
  const raw = storage.getItem(key);
  return raw ? restoreAssistantState(raw) : createAssistantState();
}

export function persistAssistantHistory(storage, state, key = ASSISTANT_STORAGE_KEY) {
  storage.setItem(key, JSON.stringify(state));
}

export function clearAssistantHistory(storage, key = ASSISTANT_STORAGE_KEY) {
  storage.removeItem(key);
}

export function clearAssistantHistoryForAccount(storage, accountId) {
  if (typeof accountId !== 'string' || !accountId) return 0;
  const prefix = `${ASSISTANT_STORAGE_KEY}:${accountId}:`;
  const keys = [];
  for (let index = 0; index < storage.length; index += 1) {
    const key = storage.key(index);
    if (key?.startsWith(prefix)) keys.push(key);
  }
  for (const key of keys) storage.removeItem(key);

  const signalKey = assistantAccountClearSignalKey(accountId);
  storage.setItem(signalKey, String(Date.now()));
  storage.removeItem(signalKey);
  try {
    if (typeof window !== 'undefined' && storage === window.localStorage) {
      window.dispatchEvent(new CustomEvent(ASSISTANT_ACCOUNT_CLEARED_EVENT, { detail: { accountId } }));
    }
  } catch { /* local deletion must still succeed when event delivery is unavailable */ }
  return keys.length;
}

export function shouldSendOnEnter(event) {
  return event.key === 'Enter' && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey && !event.isComposing && event.keyCode !== 229;
}
