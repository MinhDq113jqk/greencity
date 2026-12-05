// Thin UI adapter. The backend derives tenant/site/building/role from the
// authenticated session; the browser sends only the user's message.
function buildWorkflowResult(res) {
  return {
    text: res.reply,
    meta: {
      citations: res.citations || [],
      routes: res.routes || [],
      evaluation: res.evaluation || null,
      proposedAction: res.proposed_action || null,
      retrievalStrategy: res.retrieval_strategy || null,
      transformedQueries: res.transformed_queries || [],
      checkpoint: res.checkpoint || null,
      toolCards: res.tool_cards || [],
      steps: res.steps || [],
      backendConversationId: res.conversation_id || null,
      backendConversationVersion: res.conversation_version || null,
    },
  };
}

export function requestAssistantReply({
  client,
  question,
  messages = [],
  unitId = null,
  useWorkflow = false,
  useStreaming = false,
  backendConversationId = null,
  expectedVersion = null,
  onStreamEvent = null,
  signal,
}) {
  if (useWorkflow && (typeof client?.streamAssistantWorkflow === 'function' || typeof client?.converseAssistantWorkflow === 'function')) {
    const history = (messages || [])
      .filter(item => item && item.status === 'complete' && typeof item.text === 'string' && item.text.trim())
      .slice(-6)
      .map(item => ({ role: item.role, content: item.text.slice(0, 2000) }));
    const payload = {
      query: question,
      unit_id: unitId || null,
      history,
      ...(backendConversationId ? { conversation_id: backendConversationId } : {}),
      ...(Number.isInteger(expectedVersion) && expectedVersion >= 1 ? { expected_version: expectedVersion } : {}),
    };
    if (useStreaming && typeof client?.streamAssistantWorkflow === 'function') {
      return client.streamAssistantWorkflow(payload, { signal, onEvent: onStreamEvent }).then(buildWorkflowResult);
    }
    return client.converseAssistantWorkflow(payload, { signal }).then(buildWorkflowResult);
  }
  if (typeof client?.supportAssistant === 'function') return client.supportAssistant({ mode: 'SEARCH', query: question }, { signal, idempotencyKey: `assistant-${crypto.randomUUID()}` }).then(row => row.messages.at(-1).reply);
  if (!client || typeof client.chatAssistant !== 'function') throw new TypeError('client.chatAssistant is required');
  return client.chatAssistant(question, { signal });
}
