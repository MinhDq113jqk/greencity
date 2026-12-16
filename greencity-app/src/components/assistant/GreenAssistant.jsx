import { assistantReplyCopy } from '../../preferences/serverCopy.js';
import { messageLocale, message as copyText, phrase } from "../../preferences/messages.js";
import React, { useCallback, useEffect, useLayoutEffect, useReducer, useRef, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowUp, Brain, Check, ChevronDown, ChevronUp, Copy, History, Info, LoaderCircle, MessageCircle, Plus, RotateCcw, ShieldCheck, Sparkles, AlertCircle, Trash2 } from 'lucide-react';
import { GreenPet } from './GreenPet';
import { ASSISTANT_ACCOUNT_CLEARED_EVENT, ASSISTANT_STORAGE_KEY, MAX_QUESTION_LENGTH, assistantAccountClearSignalKey, assistantReducer, clearAssistantHistory, createAssistantState, createConversation, loadAssistantHistory, persistAssistantHistory, shouldSendOnEnter } from '../../data/assistantStore';
import { requestAssistantReply } from '../../services/greenAssistant';
import { rectsIntersect } from '../../data/focusVisibility';
import './green-assistant.css';

const useIsomorphicLayoutEffect = typeof window !== 'undefined' ? useLayoutEffect : useEffect;

const formatTime = time => new Intl.DateTimeFormat(messageLocale(), { hour: '2-digit', minute: '2-digit' }).format(time);
const formatDate = time => new Intl.DateTimeFormat(messageLocale(), { day: '2-digit', month: '2-digit', year: 'numeric' }).format(time);

function formatAssistantError(error, timedOut) {
  if (timedOut) return 'Hệ thống xử lý quá lâu. Câu hỏi đã được giữ lại; chọn Gửi lại để thử tiếp.';
  if (error?.name === 'AbortError') return 'Yêu cầu đã bị hủy. Câu hỏi vẫn được giữ lại; chọn Gửi lại để thử tiếp.';
  const messages = {
    'ERR-NETWORK': 'Không thể kết nối GreenAssistant. Kiểm tra mạng rồi thử lại.',
    'ERR-UNAUTHORIZED': 'Phiên đăng nhập không còn hợp lệ. Vui lòng đăng nhập lại.',
    'ERR-GEMINI-UNAVAILABLE': 'GreenAssistant tạm thời không khả dụng.',
    'ERR-ASSISTANT-THROTTLED': 'Bạn gửi tin nhắn hơi nhanh. Vui lòng đợi ít giây rồi thử lại.',
    'ERR-INVALID-RESPONSE': 'Hệ thống trả về phản hồi chưa hợp lệ.',
  };
  const base = messages[error?.code]
    || (error?.name === 'ApiError' && typeof error.message === 'string' && error.message.trim()
      ? error.message.trim()
      : 'Chưa nhận được câu trả lời từ hệ thống.');
  const correlation = error?.correlationId ? ` Mã đối chiếu: ${error.correlationId}.` : '';
  return `${base} Câu hỏi vẫn được giữ lại; chọn Gửi lại để thử tiếp.${correlation}`;
}

function toolCardStateLabel(card) {
  const raw = card?.state || card?.status_badge || '';
  if (raw === 'output-available') return 'Đã hoàn tất';
  if (raw === 'approval-requested') return 'Chờ xác nhận';
  if (raw === 'approval-responded') return 'Đã xác nhận';
  if (raw === 'output-denied') return 'Đã hủy';
  return raw;
}

function isWarnToolState(card) {
  const raw = card?.state || card?.status_badge || '';
  return raw === 'approval-requested' || raw === 'output-denied' || raw === 'DUE' || raw === 'ABSTAINED';
}

const SHORT_AGENT_LABELS = {
  RESIDENT_AGENT: 'Resident Agent',
  CUSTOMER_SERVICE_AGENT: 'Customer Service Agent',
  FINANCE_AGENT: 'Finance Agent',
  TECHNICAL_AGENT: 'Technical Agent',
  SECURITY_AGENT: 'Security Agent',
  COMMERCIAL_AGENT: 'Commercial Agent',
  EXECUTIVE_AGENT: 'Executive Agent',
  KNOWLEDGE_RAG: 'Advanced RAG',
};

function AssistantMemoryDrawer({ client, unitId = '', onBack }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorText, setErrorText] = useState('');
  const [prefKey, setPrefKey] = useState('response_style');
  const [prefValue, setPrefValue] = useState('');
  const [consented, setConsented] = useState(true);

  const refresh = useCallback(async () => {
    if (!client || typeof client.listAssistantMemories !== 'function') return;
    setLoading(true);
    setErrorText('');
    try {
      const res = await client.listAssistantMemories();
      setItems(Array.isArray(res?.items) ? res.items : []);
    } catch (err) {
      setErrorText(err?.message || 'Không tải được bộ nhớ hội thoại.');
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleSave = async event => {
    event.preventDefault();
    if (!client || typeof client.saveAssistantMemory !== 'function' || busy || !prefValue.trim() || !consented) return;
    setBusy(true);
    setErrorText('');
    try {
      await client.saveAssistantMemory({
        memory_type: 'LONG_TERM',
        memory_key: prefKey,
        memory_value: prefValue.trim(),
        user_consented: true,
        unit_id: unitId || null,
      });
      setPrefValue('');
      await refresh();
    } catch (err) {
      setErrorText(err?.message || 'Không lưu được tùy chọn.');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async id => {
    if (!client || typeof client.deleteAssistantMemory !== 'function' || busy) return;
    setBusy(true);
    setErrorText('');
    try {
      await client.deleteAssistantMemory(id);
      await refresh();
    } catch (err) {
      setErrorText(err?.message || 'Không xóa được mục nhớ.');
    } finally {
      setBusy(false);
    }
  };

  const handleClearAll = async () => {
    if (!client || typeof client.clearAssistantMemories !== 'function' || busy) return;
    setBusy(true);
    setErrorText('');
    try {
      await client.clearAssistantMemories({});
      await refresh();
    } catch (err) {
      setErrorText(err?.message || 'Không xóa được bộ nhớ.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="assistant-history" id="assistant-memory">
      <div className="assistant-history-heading">
        <button type="button" className="icon-button" aria-label={copyText("Quay lại trò chuyện")} onClick={onBack}>
          <ArrowLeft size={18} aria-hidden="true" />
        </button>
        <h3>{copyText("Trí nhớ hội thoại")}</h3>
        {items.length > 0 && (
          <button type="button" className="assistant-history-clear" disabled={busy} onClick={handleClearAll}>
            <Trash2 size={15} aria-hidden="true" />
            <span>{copyText("Xóa hết")}</span>
          </button>
        )}
      </div>
      <p className="assistant-history-note">{copyText("Tách biệt theo tài khoản, khu đô thị và quyền truy cập. Bạn có thể xem hoặc xóa mọi thông tin được ghi nhớ.")}</p>
      {errorText && <p className="assistant-input-error" role="alert">{errorText}</p>}
      <form onSubmit={handleSave} style={{ padding: '0 12px 10px', display: 'grid', gap: 6 }}>
        <select aria-label={copyText("Loại tùy chọn dài hạn")} value={prefKey} onChange={e => setPrefKey(e.target.value)} disabled={busy}>
          <option value="response_style">{copyText("Phong cách trả lời")}</option>
          <option value="preferred_language">{copyText("Ngôn ngữ ưu tiên")}</option>
          <option value="contact_window">{copyText("Khung giờ thuận tiện")}</option>
        </select>
        <input
          type="text"
          maxLength={300}
          placeholder={copyText("Nhập tùy chọn muốn ghi nhớ dài hạn…")}
          value={prefValue}
          onChange={e => setPrefValue(e.target.value)}
          disabled={busy}
        />
        <label style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 12 }}>
          <input type="checkbox" checked={consented} onChange={e => setConsented(e.target.checked)} />
          <span>{copyText("Cho phép lưu giữa các phiên")}</span>
        </label>
        <button type="submit" className="button-secondary" disabled={busy || !consented || !prefValue.trim()}>
          {copyText("Lưu tùy chọn")}
        </button>
      </form>
      <div className="assistant-history-list">
        {loading ? (
          <p className="assistant-history-note">{copyText("Đang tải bộ nhớ…")}</p>
        ) : items.length === 0 ? (
          <p className="assistant-history-note">{copyText("Chưa có mục nào được ghi nhớ.")}</p>
        ) : (
          items.map(it => (
            <div key={it.id} className="assistant-history-item" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <span>
                <strong>{`${it.memory_type} · ${it.memory_key}`}</strong>
                <small>{it.memory_value}</small>
              </span>
              <button type="button" className="icon-button" aria-label={copyText("Xóa mục nhớ")} disabled={busy} onClick={() => handleDelete(it.id)}>
                <Trash2 size={15} aria-hidden="true" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

function initializeHistory(historyKey) {
  try { return { state: loadAssistantHistory(window.localStorage, historyKey), canPersist: true, error: '' }; }
  catch {
    return { state: createAssistantState(), canPersist: false, error: 'Không đọc được lịch sử đã lưu. Cuộc trò chuyện hiện chỉ giữ trong phiên này; dữ liệu cũ không bị ghi đè.' };
  }
}

export function GreenAssistant({
  accountId,
  client = null,
  unitId = '',
  launcherLabel = 'Mở GreenAssistant',
  onOpenTab,
  onApplyProposedRequest,
  requestReply = requestAssistantReply,
  historyKey = ASSISTANT_STORAGE_KEY,
  initialState = null,
  defaultOpen = false,
  isOpen,
  onOpenChange,
  suggestions = ['Xem công việc quá hạn', 'Hướng dẫn kiểm tra phiếu hoàn tiền'],
  promptGroups = [],
}) {
  const [initial] = useState(() => (initialState
    ? { state: initialState, canPersist: false, error: '' }
    : initializeHistory(historyKey)));
  const [state, dispatch] = useReducer(assistantReducer, initial.state);
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const open = isOpen ?? internalOpen;
  const controlled = isOpen !== undefined;
  const setOpen = useCallback(value => {
    if (!controlled) setInternalOpen(value);
    onOpenChange?.(value);
  }, [controlled, onOpenChange]);
  const [showHistory, setShowHistory] = useState(false);
  const [showMemory, setShowMemory] = useState(false);
  const [showQuickDrawer, setShowQuickDrawer] = useState(false);
  const [serverPromptGroups, setServerPromptGroups] = useState([]);
  const [serverSuggestions, setServerSuggestions] = useState([]);
  const [selectedDomainCode, setSelectedDomainCode] = useState('');
  const [workflowEnabled, setWorkflowEnabled] = useState(false);
  const [streamingEnabled, setStreamingEnabled] = useState(false);
  const [resumeBusyId, setResumeBusyId] = useState('');
  const [resumeError, setResumeError] = useState('');
  const [storageError, setStorageError] = useState(initial.error);
  const [inputError, setInputError] = useState('');
  const [copyState, setCopyState] = useState(null);
  const [unseen, setUnseen] = useState(false);
  const [closedReply, setClosedReply] = useState(false);
  const [launcherHoverSignal, setLauncherHoverSignal] = useState(0);
  const [launcherCelebrateKey, setLauncherCelebrateKey] = useState(0);
  const [panelCelebrateKey, setPanelCelebrateKey] = useState(0);
  const [panelWelcomeKey, setPanelWelcomeKey] = useState(0);
  const rootRef = useRef(null);
  const launcherRef = useRef(null);
  const inputRef = useRef(null);
  const historyTitleRef = useRef(null);
  const messagesRef = useRef(null);
  const requests = useRef(new Map());
  const canPersist = useRef(initial.canPersist);
  const skipPersistState = useRef(null);
  const resumePersistenceAfterClear = useRef(false);
  const mounted = useRef(true);
  const openRef = useRef(open);
  const stickToBottom = useRef(true);
  const forceScroll = useRef(false);
  const copyTimer = useRef(null);
  const copyAttempt = useRef(0);
  const composing = useRef(false);
  openRef.current = open;

  const conversation = state.conversations.find(item => item.id === state.activeId);
  const pending = conversation.messages.some(message => message.status === 'pending');
  const anyPending = state.conversations.some(item => item.messages.some(message => message.status === 'pending'));
  const isListening = conversation.draft.trim().length > 0 && !pending;
  const readyToSend = conversation.draft.trim().length > 0 && !pending;

  const resetHistoryState = () => {
    canPersist.current = false;
    resumePersistenceAfterClear.current = true;
    for (const request of requests.current.values()) request.controller.abort();
    requests.current.clear();
    const emptyState = createAssistantState();
    skipPersistState.current = emptyState;
    dispatch({ type: 'clear', state: emptyState });
    setShowHistory(false);
    setShowMemory(false);
    setStorageError('');
    setInputError('');
    setCopyState(null);
    setResumeBusyId('');
    setResumeError('');
    setUnseen(false);
    setClosedReply(false);
  };

  const saveHistory = () => {
    if (!canPersist.current) return;
    try { persistAssistantHistory(window.localStorage, state, historyKey); setStorageError(''); }
    catch { setStorageError('Không lưu được lịch sử trên máy. Nội dung vẫn còn trong phiên này; đừng tải lại trước khi lưu thành công.'); }
  };
  useEffect(() => {
    if (skipPersistState.current === state) {
      skipPersistState.current = null;
      if (resumePersistenceAfterClear.current) {
        resumePersistenceAfterClear.current = false;
        canPersist.current = true;
      }
      return;
    }
    if (!canPersist.current) return;
    try { persistAssistantHistory(window.localStorage, state, historyKey); setStorageError(''); }
    catch { setStorageError('Không lưu được lịch sử trên máy. Nội dung vẫn còn trong phiên này; đừng tải lại trước khi lưu thành công.'); }
  }, [state, historyKey]);

  const optionsStateRef = useRef({ loaded: false, workflow: false, streaming: false, unitKey: '' });
  const optionsPromiseRef = useRef(null);
  const optionsSeqRef = useRef(0);

  const effectiveGroups = serverPromptGroups.length > 0 ? serverPromptGroups : promptGroups;
  const activeGroup = effectiveGroups.find(group => group.code === selectedDomainCode) || effectiveGroups[0] || null;
  const activeSuggestions = activeGroup?.prompts?.length > 0
    ? activeGroup.prompts
    : (serverSuggestions.length > 0 ? serverSuggestions : suggestions);

  const fetchAssistantCapabilities = (targetUnitId = unitId) => {
    const unitKey = String(targetUnitId || '');
    if (!client || typeof client.portalGet !== 'function') {
      optionsStateRef.current = { loaded: true, workflow: false, streaming: false, unitKey };
      return Promise.resolve(optionsStateRef.current);
    }
    if (optionsPromiseRef.current && optionsStateRef.current.unitKey === unitKey) {
      return optionsPromiseRef.current;
    }
    const seq = ++optionsSeqRef.current;
    optionsStateRef.current = { ...optionsStateRef.current, unitKey };
    const p = client.portalGet('/assistant/options', unitKey ? { unit_id: unitKey } : undefined)
      .then(data => {
        const next = {
          loaded: true,
          workflow: Boolean(data?.workflow_enabled),
          streaming: Boolean(data?.streaming_enabled),
          unitKey,
        };
        if (seq !== optionsSeqRef.current) return next;
        optionsStateRef.current = next;
        if (mounted.current) {
          setWorkflowEnabled(next.workflow);
          setStreamingEnabled(next.streaming);
          const nextGroups = Array.isArray(data?.prompt_groups)
            ? data.prompt_groups.filter(g => g && Array.isArray(g.prompts) && g.prompts.length > 0)
            : [];
          const nextPrompts = Array.isArray(data?.suggested_prompts)
            ? data.suggested_prompts.filter(item => typeof item === 'string' && item.trim())
            : [];
          setServerPromptGroups(nextGroups);
          setServerSuggestions(nextPrompts);
          if (nextGroups.length > 0) {
            setSelectedDomainCode(prev => (
              nextGroups.some(g => g.code === prev)
                ? prev
                : (data?.active_domain_code || nextGroups[0].code)
            ));
          }
        }
        return next;
      })
      .catch(() => {
        const fallback = { loaded: false, workflow: false, streaming: false, unitKey };
        if (seq !== optionsSeqRef.current) return fallback;
        optionsStateRef.current = fallback;
        if (mounted.current) {
          setWorkflowEnabled(false);
          setStreamingEnabled(false);
        }
        return fallback;
      })
      .finally(() => {
        if (seq === optionsSeqRef.current) {
          optionsPromiseRef.current = null;
        }
      });
    optionsPromiseRef.current = p;
    return p;
  };

  useEffect(() => {
    if (!client || typeof client.portalGet !== 'function') {
      optionsStateRef.current = { loaded: true, workflow: false, streaming: false, unitKey: String(unitId || '') };
      setWorkflowEnabled(false);
      setStreamingEnabled(false);
      setServerPromptGroups([]);
      setServerSuggestions([]);
      return undefined;
    }
    optionsStateRef.current = { loaded: false, workflow: false, streaming: false, unitKey: String(unitId || '') };
    optionsPromiseRef.current = null;
    void fetchAssistantCapabilities(unitId);
    return undefined;
  }, [client, unitId]);

  useEffect(() => {
    mounted.current = true;
    const clearSignalKey = assistantAccountClearSignalKey(accountId);
    const otherWindowChanged = event => {
      if ((event.key === historyKey || (clearSignalKey && event.key === clearSignalKey)) && event.newValue === null) {
        resetHistoryState();
        try { clearAssistantHistory(window.localStorage, historyKey); }
        catch {
          resumePersistenceAfterClear.current = false;
          setStorageError('Không thể xóa bản sao lịch sử trên thiết bị; dữ liệu cũ vẫn có thể còn trong trình duyệt.');
        }
        return;
      }
      if (event.key !== historyKey && event.key !== null) return;
      canPersist.current = false;
      setStorageError('Lịch sử đã thay đổi ở cửa sổ khác. Phiên này tạm ngừng lưu để tránh ghi đè; hãy giữ cửa sổ mở nếu còn nội dung cần lưu.');
    };
    const sameWindowAccountCleared = event => {
      if (event.detail?.accountId === accountId) resetHistoryState();
    };
    window.addEventListener('storage', otherWindowChanged);
    window.addEventListener(ASSISTANT_ACCOUNT_CLEARED_EVENT, sameWindowAccountCleared);
    return () => {
      mounted.current = false;
      for (const request of requests.current.values()) request.controller.abort();
      clearTimeout(copyTimer.current);
      window.removeEventListener('storage', otherWindowChanged);
      window.removeEventListener(ASSISTANT_ACCOUNT_CLEARED_EVENT, sameWindowAccountCleared);
    };
  }, [accountId, historyKey]);

  useEffect(() => {
    if (!open) return;
    setClosedReply(false);
    if (showHistory) historyTitleRef.current?.focus();
    else inputRef.current?.focus({ preventScroll: true });
  }, [open, showHistory, state.activeId]);

  useEffect(() => {
    if (!open) return;
    const revealFocusedControl = event => {
      const root = rootRef.current;
      if (!root || root.contains(event.target) || document.querySelector('dialog[open]')) return;
      if (!event.target.matches('button, input, select, textarea, a[href], [tabindex="0"]')) return;
      const target = event.target.getBoundingClientRect();
      const panel = root.querySelector('.assistant-panel')?.getBoundingClientRect();
      if (rectsIntersect(target, panel)) setOpen(false);
    };
    document.addEventListener('focusin', revealFocusedControl);
    return () => document.removeEventListener('focusin', revealFocusedControl);
  }, [open, setOpen]);

  useIsomorphicLayoutEffect(() => {
    if (!open || showHistory || showMemory || !messagesRef.current) return;
    stickToBottom.current = true;
    forceScroll.current = true;
    messagesRef.current.scrollTop = conversation.messages.length === 0 ? 0 : messagesRef.current.scrollHeight;
    setUnseen(false);
    setInputError('');
    setCopyState(null);
  }, [open, showHistory, showMemory, state.activeId]);

  useIsomorphicLayoutEffect(() => {
    const list = messagesRef.current;
    if (!list || !open || showHistory || showMemory) return;
    if (conversation.messages.length === 0) {
      list.scrollTop = 0;
      forceScroll.current = false;
      setUnseen(false);
      return;
    }
    if (forceScroll.current || stickToBottom.current) {
      list.scrollTop = list.scrollHeight;
      forceScroll.current = false;
      setUnseen(false);
    } else setUnseen(true);
  }, [conversation.messages, open, showHistory, showMemory]);

  useIsomorphicLayoutEffect(() => {
    const input = inputRef.current;
    if (!input) return;
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
  }, [conversation.draft, open, showHistory, showMemory]);

  const close = () => {
    setOpen(false);
    requestAnimationFrame(() => launcherRef.current?.focus({ preventScroll: true }));
  };

  const runRequest = async (conversationId, message, question, context, convMeta = {}) => {
    const controller = new AbortController();
    const request = { controller, conversationId, timedOut: false };
    let streamedCards = [];
    requests.current.set(message.id, request);
    const timeout = setTimeout(() => { request.timedOut = true; controller.abort(); }, 45000);
    try {
      if (!optionsStateRef.current.loaded && client && typeof client.portalGet === 'function') {
        await fetchAssistantCapabilities();
      }
      const wfActive = optionsStateRef.current.loaded ? optionsStateRef.current.workflow : workflowEnabled;
      const streamActive = optionsStateRef.current.loaded ? optionsStateRef.current.streaming : streamingEnabled;
      const invokeReply = metaOverride => requestReply({
        client,
        question,
        messages: context,
        unitId,
        useWorkflow: wfActive,
        useStreaming: wfActive && streamActive,
        backendConversationId: metaOverride.backendConversationId || null,
        expectedVersion: metaOverride.backendConversationVersion || null,
        onStreamEvent: evt => {
          if (controller.signal.aborted || !mounted.current || !evt) return;
          if (evt.event === 'step' && evt.data?.label) {
            dispatch({ type: 'stream', conversationId, messageId: message.id, streamStep: evt.data.label });
          } else if (evt.event === 'text-delta' && evt.data?.delta) {
            dispatch({ type: 'stream', conversationId, messageId: message.id, appendText: evt.data.delta });
          } else if (evt.event === 'tool' && evt.data) {
            streamedCards.push(evt.data);
            dispatch({ type: 'stream', conversationId, messageId: message.id, streamCards: [...streamedCards] });
          }
        },
        attempt: message.attempt,
        signal: controller.signal,
      });

      let answer;
      let resetBackendConv = false;
      try {
        answer = await invokeReply(convMeta);
      } catch (firstError) {
        const staleSessionCodes = new Set(['ERR-NOT-FOUND', 'ERR-CONFLICT', 'ERR-RESOURCE-VERSION']);
        if (convMeta.backendConversationId && staleSessionCodes.has(firstError?.code) && !controller.signal.aborted) {
          streamedCards = [];
          resetBackendConv = true;
          answer = await invokeReply({ backendConversationId: null, backendConversationVersion: null });
        } else {
          throw firstError;
        }
      }
      if (controller.signal.aborted || !mounted.current) return;
      const replyText = typeof answer === 'string' ? answer : answer?.text;
      const replyMeta = typeof answer === 'object' && answer ? answer.meta : undefined;
      if (typeof replyText !== 'string' || !replyText.trim()) throw new Error('Hệ thống chưa trả về nội dung. Chọn Gửi lại để thử lại câu hỏi này.');
      dispatch({ type: 'resolve', conversationId, messageId: message.id, text: replyText, meta: replyMeta, resetBackendConversation: resetBackendConv, now: Date.now() });
      if (openRef.current) setPanelCelebrateKey(value => value + 1);
      else {
        setClosedReply(true);
        setLauncherCelebrateKey(value => value + 1);
      }
    } catch (error) {
      if (!mounted.current || (controller.signal.aborted && !request.timedOut)) return;
      const errorText = formatAssistantError(error, request.timedOut);
      dispatch({ type: 'reject', conversationId, messageId: message.id, error: errorText, now: Date.now() });
      if (!openRef.current) setClosedReply(true);
    } finally {
      clearTimeout(timeout);
      requests.current.delete(message.id);
    }
  };

  const isRequestRunning = () => [...requests.current.values()].some(request => request.conversationId === conversation.id);
  const send = (text = conversation.draft) => {
    const question = text.trim();
    if (!question || pending || isRequestRunning()) return;
    if (question.length > MAX_QUESTION_LENGTH) { setInputError(`Câu hỏi quá dài. Vui lòng rút gọn còn tối đa ${MAX_QUESTION_LENGTH} ký tự.`); return; }
    const now = Date.now();
    const user = { id: crypto.randomUUID(), role: 'user', text: question, status: 'complete', createdAt: now };
    const assistant = { id: crypto.randomUUID(), role: 'assistant', text: '', status: 'pending', replyTo: user.id, attempt: 1, createdAt: now };
    const convMeta = {
      backendConversationId: conversation.backendConversationId || null,
      backendConversationVersion: conversation.backendConversationVersion || null,
    };
    forceScroll.current = true;
    setInputError('');
    setResumeError('');
    dispatch({ type: 'send', conversationId: conversation.id, user, assistant, now });
    void runRequest(conversation.id, assistant, question, [...conversation.messages, user], convMeta);
    inputRef.current?.focus({ preventScroll: true });
  };
  const retry = message => {
    if (pending || isRequestRunning()) return;
    const original = conversation.messages.find(item => item.id === message.replyTo);
    if (!original) return;
    const convMeta = {
      backendConversationId: conversation.backendConversationId || null,
      backendConversationVersion: conversation.backendConversationVersion || null,
    };
    forceScroll.current = true;
    setResumeError('');
    dispatch({ type: 'retry', conversationId: conversation.id, messageId: message.id, now: Date.now() });
    void runRequest(conversation.id, { ...message, attempt: message.attempt + 1 }, original.text, conversation.messages.slice(0, conversation.messages.indexOf(original) + 1), convMeta);
  };
  const handleCheckpointDecision = async (message, decision) => {
    const checkpoint = message.meta?.checkpoint;
    const backendConvId = conversation.backendConversationId || message.meta?.backendConversationId;
    const expectedVer = conversation.backendConversationVersion || message.meta?.backendConversationVersion || 1;
    if (!checkpoint?.checkpoint_id || !backendConvId || !client || typeof client.resumeAssistantWorkflow !== 'function' || resumeBusyId) return;
    setResumeBusyId(checkpoint.checkpoint_id);
    setResumeError('');
    try {
      const res = await client.resumeAssistantWorkflow({
        conversation_id: backendConvId,
        expected_version: expectedVer,
        checkpoint_id: checkpoint.checkpoint_id,
        decision,
      });
      if (!mounted.current) return;
      const existingCards = Array.isArray(message.meta?.toolCards) ? message.meta.toolCards : [];
      dispatch({
        type: 'update_meta',
        conversationId: conversation.id,
        messageId: message.id,
        backendConversationId: res.conversation_id,
        backendConversationVersion: res.conversation_version,
        meta: {
          checkpoint: res.checkpoint,
          proposedAction: null,
          toolCards: res.tool_card ? [...existingCards, res.tool_card] : existingCards,
        },
        now: Date.now(),
      });
      setPanelCelebrateKey(value => value + 1);
    } catch (error) {
      if (!mounted.current) return;
      const errMsg = error?.code === 'ERR-ASSISTANT-CHECKPOINT-STALE'
        ? copyText('Đề xuất này đã được xử lý hoặc không còn hiệu lực.')
        : (typeof error?.message === 'string' && error.message.trim()
          ? error.message.trim()
          : copyText('Không thể xử lý xác nhận lúc này. Vui lòng thử lại.'));
      setResumeError(errMsg);
    } finally {
      if (mounted.current) setResumeBusyId('');
    }
  };
  const copy = async message => {
    const attempt = ++copyAttempt.current;
    clearTimeout(copyTimer.current);
    try {
      await navigator.clipboard.writeText(message.text);
      if (!mounted.current || attempt !== copyAttempt.current) return;
      setCopyState({ id: message.id, success: true });
      setPanelCelebrateKey(value => value + 1);
      copyTimer.current = setTimeout(() => setCopyState(null), 2200);
    } catch {
      if (mounted.current && attempt === copyAttempt.current) setCopyState({ id: message.id, success: false });
    }
  };
  const scrollToLatest = () => {
    messagesRef.current.scrollTop = messagesRef.current.scrollHeight;
    stickToBottom.current = true;
    setUnseen(false);
  };
  const newConversation = () => {
    dispatch({ type: 'new', conversation: createConversation() });
    setShowHistory(false);
    setShowMemory(false);
    setPanelWelcomeKey(value => value + 1);
    inputRef.current?.focus();
  };
  const clearHistory = () => {
    if (!window.confirm('Xóa lịch sử trò chuyện của site hiện tại? Thao tác này không thể hoàn tác.')) return;
    try { clearAssistantHistory(window.localStorage, historyKey); }
    catch {
      setStorageError('Không xóa được lịch sử trên thiết bị; dữ liệu cũ vẫn có thể còn trong trình duyệt.');
      return;
    }
    resetHistoryState();
  };

  return <div ref={rootRef} className={`green-assistant ${open ? 'is-open' : ''}`}>
    <button ref={launcherRef} hidden={open} className="assistant-launcher" onClick={() => setOpen(true)} onPointerEnter={() => setLauncherHoverSignal(value => value + 1)} aria-label={phrase(`${launcherLabel}{0}`, closedReply ? ', có phản hồi mới' : '')} aria-expanded={open} aria-controls="green-assistant-panel">
      <span className="assistant-launcher-label" aria-hidden="true">GreenAssistant</span>
      <GreenPet playWelcome thinking={anyPending} celebrateKey={launcherCelebrateKey} hoverSignal={launcherHoverSignal} />
      {closedReply && <span className="assistant-unread-dot" aria-hidden="true" />}
    </button>

    {open && <section id="green-assistant-panel" className="assistant-panel" role="dialog" aria-modal="false" aria-labelledby="assistant-title" onKeyDown={event => {
      if (event.key === 'Escape' && !composing.current) { event.stopPropagation(); if (showHistory || showMemory) { setShowHistory(false); setShowMemory(false); } else close(); }
    }}>
      <header className="assistant-header">
        <div className="assistant-avatar"><GreenPet playWelcome welcomeKey={panelWelcomeKey} thinking={pending} listening={isListening} celebrateKey={panelCelebrateKey} /></div>
        <div className="assistant-heading"><h2 id="assistant-title">GreenAssistant</h2><p>{copyText("Trợ lý hỗ trợ GreenCity")}</p></div>
        <div className="assistant-header-actions">
          {client && typeof client.listAssistantMemories === 'function' && <button className="icon-button" aria-label={copyText("Trí nhớ hội thoại")} title={copyText("Trí nhớ hội thoại")} aria-expanded={showMemory} aria-controls="assistant-memory" onClick={() => { setShowHistory(false); setShowMemory(!showMemory); }}><Brain size={18} aria-hidden="true" /></button>}
          <button className="icon-button" aria-label={copyText("Lịch sử trò chuyện")} title={copyText("Lịch sử trò chuyện")} aria-expanded={showHistory} aria-controls="assistant-history" onClick={() => { setShowMemory(false); setShowHistory(!showHistory); }}><History size={18} aria-hidden="true" /></button>
          <button className="icon-button" aria-label={copyText("Tạo cuộc trò chuyện mới")} title={copyText("Tạo cuộc trò chuyện mới")} onClick={newConversation}><Plus size={20} aria-hidden="true" /></button>
          <button className="icon-button" aria-label={copyText("Thu gọn GreenAssistant")} title={copyText("Thu gọn (Esc)")} onClick={close}><ChevronDown size={20} aria-hidden="true" /></button>
        </div>
      </header>

      {storageError && <div className="assistant-storage-error" role="alert"><AlertCircle size={16} aria-hidden="true" /><div>{storageError}{canPersist.current && <button onClick={saveHistory}>{copyText("Thử lưu lại lịch sử")}</button>}</div></div>}

      {showMemory ? <AssistantMemoryDrawer client={client} unitId={unitId} onBack={() => setShowMemory(false)} /> : showHistory ? <div className="assistant-history" id="assistant-history">
        <div className="assistant-history-heading"><button className="icon-button" aria-label={copyText("Quay lại trò chuyện")} onClick={() => setShowHistory(false)}><ArrowLeft size={18} aria-hidden="true" /></button><h3 ref={historyTitleRef} tabIndex={-1}>{copyText("Lịch sử trò chuyện")}</h3><button type="button" className="assistant-history-clear" aria-label={copyText("Xóa lịch sử trò chuyện")} title={copyText("Xóa lịch sử trò chuyện")} onClick={clearHistory}><Trash2 size={15} aria-hidden="true" /><span>{copyText("Xóa")}</span></button></div>
        <p className="assistant-history-note">{copyText("Lịch sử được lưu riêng theo site trên thiết bị này. Bạn có thể xóa lịch sử site hiện tại tại đây.")}</p>
        <div className="assistant-history-list">{[...state.conversations].sort((a, b) => b.updatedAt - a.updatedAt).map(item => <button key={item.id} className={`assistant-history-item ${state.activeId === item.id ? 'is-active' : ''}`} aria-current={state.activeId === item.id ? 'true' : undefined} onClick={() => { dispatch({ type: 'select', id: item.id }); setShowHistory(false); }}>
          <MessageCircle size={18} aria-hidden="true" /><span><strong>{item.messages.length ? item.title : item.draft || copyText("Cuộc trò chuyện mới")}</strong><small>{formatDate(item.updatedAt)} · {phrase("{0} câu hỏi", item.messages.filter(message => message.role === 'user').length)}{item.draft ? copyText(" · Có nháp") : ''}</small></span>{item.messages.some(message => message.status === 'pending') && <LoaderCircle size={16} className="assistant-spinner" aria-label={copyText("Đang xử lý")} />}
        </button>)}</div>
      </div> : <>
        <div className="assistant-conversation-label"><span>{conversation.messages.length ? conversation.title : copyText("Cuộc trò chuyện mới")}</span><span className="assistant-source-badge">{copyText("Có nguồn tham chiếu")}</span></div>
        <div className="assistant-log-wrap">
          <div ref={messagesRef} className="assistant-messages" role="log" aria-label={copyText("Nội dung trò chuyện")} aria-live="polite" aria-relevant="additions text" aria-busy={pending} tabIndex={0} onScroll={event => {
            const list = event.currentTarget;
            stickToBottom.current = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
            if (stickToBottom.current) setUnseen(false);
          }}>
            {conversation.messages.length === 0 && <div className="assistant-welcome"><GreenPet playWelcome welcomeKey={panelWelcomeKey} thinking={pending} listening={isListening} celebrateKey={panelCelebrateKey} /><h3>{copyText("Mình có thể giúp gì cho bạn?")}</h3><p>{copyText("Chọn nhanh câu hỏi theo đúng phân quyền nghiệp vụ bên dưới để tiết kiệm thời gian.")}</p>{effectiveGroups.length > 1 && <div className="assistant-domain-tabs" role="tablist" aria-label={copyText("Nhóm câu hỏi theo nghiệp vụ")}>{effectiveGroups.map(group => <button key={group.code} type="button" role="tab" aria-selected={activeGroup?.code === group.code} className={activeGroup?.code === group.code ? 'is-active' : ''} onClick={() => setSelectedDomainCode(group.code)}>{copyText(group.label)}</button>)}</div>}<div className="assistant-suggestions">{activeSuggestions.map(question => <button key={question} type="button" onClick={() => send(copyText(question))}><span>{copyText(question)}</span><ArrowUp size={15} aria-hidden="true" /></button>)}</div></div>}
            {conversation.messages.map(message => <article key={message.id} className={`assistant-message assistant-message-${message.role} is-${message.status}`} aria-label={message.role === 'user' ? copyText("Tin nhắn của bạn") : copyText("Tin nhắn GreenAssistant")}>
              <div className="assistant-message-meta"><span>{message.role === 'user' ? copyText("Bạn") : (message.meta?.agentCode ? `GreenAssistant · ${SHORT_AGENT_LABELS[message.meta.agentCode] || message.meta.agentCode}` : 'GreenAssistant')}</span><time dateTime={new Date(message.createdAt).toISOString()}>{formatTime(message.createdAt)}</time></div>
              {message.role === 'assistant' && message.status === 'complete' && message.meta?.steps?.length > 0 && <details className="assistant-step-trace">
                <summary>{phrase("Tiến trình xử lý ({0} bước)", message.meta.steps.length)}</summary>
                <ol>{message.meta.steps.map((st, sIdx) => <li key={`${st.step}:${sIdx}`}>{st.label}</li>)}</ol>
              </details>}
              {message.status === 'pending'
                ? ((message.streamStep || message.streamText || message.streamCards?.length > 0)
                  ? <div className="assistant-stream-live">
                    {message.streamStep && <span className="assistant-stream-step"><LoaderCircle size={12} className="assistant-spinner" aria-hidden="true" /><span>{message.streamStep}</span></span>}
                    {message.streamCards?.length > 0 && <div className="assistant-tool-cards">
                      {message.streamCards.map((card, cIdx) => <div key={`${card.tool_name || card.tool || 'tool'}:${cIdx}`} className="assistant-tool-card">
                        <div className="assistant-tool-card-head"><strong>{card.title}</strong>{toolCardStateLabel(card) && <span className={`assistant-tool-badge ${isWarnToolState(card) ? 'is-warn' : ''}`}>{copyText(toolCardStateLabel(card))}</span>}</div>
                        <p className="assistant-tool-card-summary">{card.summary}</p>
                      </div>)}
                    </div>}
                    {message.streamText
                      ? <div className="assistant-message-bubble">{assistantReplyCopy(message.streamText)}</div>
                      : <div className="assistant-message-bubble assistant-typing" aria-hidden="true"><span /><span /><span /></div>}
                  </div>
                  : <div className="assistant-message-bubble assistant-typing" aria-hidden="true"><span /><span /><span /></div>)
                : message.status === 'error' ? <div className="assistant-message-error" role="alert"><strong><AlertCircle size={16} aria-hidden="true" />{copyText("Chưa thể trả lời câu hỏi này")}</strong><p>{copyText(message.error)}</p><button onClick={() => retry(message)} disabled={pending}><RotateCcw size={15} aria-hidden="true" />{copyText("Gửi lại câu hỏi")}</button></div>
                  : <div className="assistant-message-bubble">{message.role === 'assistant' ? assistantReplyCopy(message.text) : message.text}</div>}
              {message.role === 'assistant' && message.status === 'complete' && message.meta?.toolCards?.length > 0 && <div className="assistant-tool-cards">
                {message.meta.toolCards.map((card, cIdx) => <div key={`${card.tool_name || card.tool || 'tool'}:${cIdx}`} className="assistant-tool-card">
                  <div className="assistant-tool-card-head">
                    <strong>{card.title}</strong>
                    {toolCardStateLabel(card) && <span className={`assistant-tool-badge ${isWarnToolState(card) ? 'is-warn' : ''}`}>{copyText(toolCardStateLabel(card))}</span>}
                  </div>
                  <p className="assistant-tool-card-summary">{card.summary}</p>
                  {card.items?.length > 0 && <dl className="assistant-tool-card-items">
                    {card.items.map((row, rIdx) => <React.Fragment key={`${row.label || row.slot || rIdx}:${rIdx}`}><dt>{row.label || row.slot}</dt><dd>{row.value}</dd></React.Fragment>)}
                  </dl>}
                </div>)}
              </div>}
              {message.role === 'assistant' && message.status === 'complete' && message.meta?.citations?.length > 0 && <div className="assistant-workflow-citations">
                {message.meta.citations.map((cite, idx) => <span key={`${cite.id}:${idx}`} className="assistant-citation-pill" title={cite.excerpt || cite.title}>{`[${idx + 1}] ${cite.title}${cite.section ? ` · ${cite.section}` : ''}`}</span>)}
              </div>}
              {message.role === 'assistant' && message.status === 'complete' && message.meta?.checkpoint && <div className="assistant-hitl-card">
                <div className="assistant-hitl-head">
                  <strong>{message.meta.checkpoint.action_kind === 'CREATE_AMENITY_PROPOSAL'
                    ? copyText("Đề xuất mở thêm tiện ích nội khu")
                    : (message.meta.checkpoint.title || copyText("Đề xuất tạo yêu cầu dịch vụ"))}</strong>
                  <span className={`assistant-tool-badge ${message.meta.checkpoint.status === 'AWAITING_APPROVAL' || message.meta.checkpoint.status === 'COLLECTING_SLOTS' ? 'is-warn' : ''}`}>
                    {message.meta.checkpoint.status === 'COLLECTING_SLOTS' ? copyText("Cần bổ sung thông tin")
                      : message.meta.checkpoint.status === 'AWAITING_APPROVAL' ? copyText("Cần xác nhận của bạn")
                        : message.meta.checkpoint.status === 'EXECUTED' && (message.meta.checkpoint.created_request_code || message.meta.checkpoint.created_proposal_code)
                          ? phrase("Đã tạo phiếu {0}", message.meta.checkpoint.created_request_code || message.meta.checkpoint.created_proposal_code)
                          : copyText("Đã hủy đề xuất")}
                  </span>
                </div>
                {message.meta.checkpoint.status === 'COLLECTING_SLOTS' && message.meta.checkpoint.available_units?.length > 0 && <>
                  <small>{copyText("Chọn nhanh căn hộ để tiếp tục:")}</small>
                  <div className="assistant-unit-pills">
                    {message.meta.checkpoint.available_units.map(u => <button key={u.id} type="button" disabled={pending} onClick={() => send(u.unit_number)}>{u.building_name ? `${u.unit_number} · ${u.building_name}` : u.unit_number}</button>)}
                  </div>
                </>}
                {message.meta.checkpoint.status === 'AWAITING_APPROVAL' && <div className="assistant-hitl-actions">
                  {client && typeof client.resumeAssistantWorkflow === 'function' && (conversation.backendConversationId || message.meta.backendConversationId) && <>
                    <button type="button" className="assistant-hitl-approve" disabled={Boolean(resumeBusyId) || pending} onClick={() => handleCheckpointDecision(message, 'APPROVE')}>
                      {resumeBusyId === message.meta.checkpoint.checkpoint_id ? copyText("Đang xác nhận…") : copyText("Xác nhận tạo yêu cầu")}
                    </button>
                    <button type="button" className="assistant-hitl-cancel" disabled={Boolean(resumeBusyId) || pending} onClick={() => handleCheckpointDecision(message, 'CANCEL')}>
                      {copyText("Hủy đề xuất")}
                    </button>
                  </>}
                  {onApplyProposedRequest && message.meta.proposedAction && <button type="button" className="button-secondary" onClick={() => onApplyProposedRequest(message.meta.proposedAction)}>{copyText("Điền vào biểu mẫu tạo yêu cầu")}</button>}
                </div>}
                {resumeError && message.meta.checkpoint.status === 'AWAITING_APPROVAL' && <p className="assistant-hitl-error" role="alert">{resumeError}</p>}
              </div>}
              {message.role === 'assistant' && message.status === 'complete' && message.meta?.proposedAction && (
                !message.meta?.checkpoint || message.meta.proposedAction.kind === 'OPEN_TAB'
              ) && <div className="assistant-workflow-action">
                {message.meta.proposedAction.kind === 'OPEN_TAB' && onOpenTab && message.meta.proposedAction.target_tab && <button type="button" className="button-secondary" onClick={() => onOpenTab(message.meta.proposedAction.target_tab)}>{copyText('Mở phân hệ liên quan')}</button>}
                {!message.meta?.checkpoint && message.meta.proposedAction.kind === 'CREATE_SERVICE_REQUEST' && onApplyProposedRequest && <div className="assistant-action-proposal">
                  <strong>{message.meta.proposedAction.title}</strong>
                  {message.meta.proposedAction.category_name && <small>{message.meta.proposedAction.category_name}</small>}
                  <button type="button" className="button-secondary" onClick={() => onApplyProposedRequest(message.meta.proposedAction)}>{copyText('Điền vào biểu mẫu tạo yêu cầu')}</button>
                </div>}
              </div>}
              {message.role === 'assistant' && message.status === 'complete' && <div className="assistant-copy-row"><button onClick={() => copy(message)} aria-label={copyText("Sao chép câu trả lời")}>{copyState?.id === message.id && copyState.success ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}{copyState?.id === message.id && copyState.success ? copyText("Đã sao chép") : copyText("Sao chép")}</button>{copyState?.id === message.id && !copyState.success && <p role="status">{copyText("Không sao chép được. Bạn có thể bôi đen câu trả lời và nhấn Ctrl+C.")}</p>}</div>}
            </article>)}
          </div>
          {unseen && <button className="assistant-latest" onClick={scrollToLatest}><ArrowDown size={15} aria-hidden="true" />{copyText("Tin nhắn mới nhất")}</button>}
        </div>
        <form className="assistant-composer" onSubmit={event => { event.preventDefault(); send(); }}>
          <div className="assistant-composer-bar">
            <div className="assistant-processing" role="status" aria-live="polite">{pending && <><LoaderCircle size={14} className="assistant-spinner" aria-hidden="true" /><span>{copyText("GreenAssistant đang trả lời...")}</span></>}</div>
            {conversation.messages.length > 0 && activeSuggestions.length > 0 && <button type="button" className={`assistant-quick-toggle ${showQuickDrawer ? 'is-open' : ''}`} aria-expanded={showQuickDrawer} onClick={() => setShowQuickDrawer(value => !value)}><Sparkles size={13} aria-hidden="true" /><span>{phrase("Gợi ý nhanh ({0})", activeSuggestions.length)}</span>{showQuickDrawer ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronUp size={13} aria-hidden="true" />}</button>}
          </div>
          {conversation.messages.length > 0 && showQuickDrawer && activeSuggestions.length > 0 && <div className="assistant-quick-drawer" aria-label={copyText("Gợi ý câu hỏi nhanh theo nghiệp vụ")}>
            {effectiveGroups.length > 1 && <div className="assistant-domain-tabs">{effectiveGroups.map(group => <button key={group.code} type="button" className={activeGroup?.code === group.code ? 'is-active' : ''} onClick={() => setSelectedDomainCode(group.code)}>{copyText(group.label)}</button>)}</div>}
            <div className="assistant-quick-list">{activeSuggestions.map(question => <button key={question} type="button" disabled={pending} onClick={() => { setShowQuickDrawer(false); send(copyText(question)); }}><span>{copyText(question)}</span><ArrowUp size={13} aria-hidden="true" /></button>)}</div>
          </div>}
          <label htmlFor="assistant-question" className="sr-only">{copyText("Nhập tin nhắn cho GreenAssistant")}</label>
          <div className="assistant-input-wrap"><textarea ref={inputRef} id="assistant-question" rows={2} placeholder={pending ? copyText("Bạn có thể soạn trước câu hỏi tiếp theo…") : copyText("Nhập câu hỏi của bạn…")} value={conversation.draft} aria-describedby={`assistant-keyboard-hint${inputError ? ' assistant-input-error' : ''}`} aria-invalid={inputError ? true : undefined}
            onChange={event => { dispatch({ type: 'draft', conversationId: conversation.id, text: event.target.value }); setInputError(''); }}
            onCompositionStart={() => { composing.current = true; }} onCompositionEnd={() => { composing.current = false; }}
            onKeyDown={event => { if (!composing.current && shouldSendOnEnter(event.nativeEvent)) { event.preventDefault(); send(); } }} />
            <button className="assistant-send" type="submit" disabled={!readyToSend} aria-label={pending ? copyText("Đang xử lý câu hỏi") : copyText("Gửi tin nhắn")} title={pending ? copyText("Đang xử lý, bạn vẫn có thể soạn câu hỏi tiếp theo") : copyText("Gửi tin nhắn (Enter)")}>{pending ? <LoaderCircle size={19} className="assistant-spinner" aria-hidden="true" /> : <ArrowUp size={20} aria-hidden="true" />}</button>
          </div>
          {inputError && <p className="assistant-input-error" id="assistant-input-error" role="alert">{inputError}</p>}
          <div className="assistant-input-hint"><span id="assistant-keyboard-hint">{copyText("Enter để gửi · Shift + Enter xuống dòng")}</span>{conversation.draft.length > 1600 && <span>{conversation.draft.length}/{MAX_QUESTION_LENGTH}</span>}</div>
        </form>
      </>}
      <details className="assistant-privacy"><summary><ShieldCheck size={13} aria-hidden="true" />{storageError ? copyText("Lịch sử chưa được lưu") : copyText("Lịch sử lưu trên máy này")}<Info size={13} aria-hidden="true" /></summary><p>{copyText("Cuộc trò chuyện được xử lý an toàn qua tài khoản bạn đã đăng nhập. Lịch sử chỉ lưu trên thiết bị này theo từng khu đô thị; nhấn Xóa trong mục Lịch sử để xóa riêng khu đô thị hiện tại, hoặc đăng xuất để xóa lịch sử của tài khoản. Vui lòng không nhập mật khẩu, mã OTP hay thông tin nhạy cảm.")}</p></details>
    </section>}
  </div>;
}
