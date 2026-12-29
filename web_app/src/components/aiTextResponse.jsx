import { useState, useRef, useEffect, useCallback } from 'react';

/**
 * HTTP/SSE version of useTextAgent, replacing the old WebSocket implementation.
 * Talks to the BFF's POST /chatV1 endpoint, which streams frames of the form:
 *   data: {"type": "meta", "response_id": "...", "conversation_id": "..."}
 *   data: {"type": "delta", "content": "..."}
 *   data: {"type": "consent", "link": "...", "response_id": "...", "agent_response": "..."}
 *   data: {"type": "done", "response_id": "...", "link": "", "agent_response": "...", "ticket_number": ...}
 *   data: {"type": "error", "error": "..."}
 */
const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/+$/, '');
// const CHAT_ENDPOINT = API_BASE ? `${API_BASE}/api/chatV1` : '/api/chatV1'; // same-origin BFF route; adjust if BFF is on a different host
const CHAT_ENDPOINT = "http://127.0.0.1:8000/chatV1"
const BUTTON_ENDPOINT = API_BASE ? `${API_BASE}/api/button` : '/api/button';
const useTextAgent = (onAgentMessage, setLoading, handleLogout, initialSessionId = "", selectedLanguage = "en") => {
  const [messages, setMessages] = useState([]);
  const [currentDelta, setCurrentDelta] = useState('');
  const [status, setStatus] = useState('disconnected'); // 'disconnected' | 'connecting' | 'connected' | 'streaming'
  const [progressLabel, setProgressLabel] = useState('');
  const [sessionId, setSessionId] = useState(null); // holds conversation_id, kept for API-shape parity with old hook
  const [isTextActive, setTextActive] = useState(false);

  const callbackRef = useRef(onAgentMessage);
  const currentDeltaRef = useRef('');
  const conversationIdRef = useRef(initialSessionId || null);
  const previousResponseIdRef = useRef('');
  const agentNameRef = useRef('');
  const interactionIdRef = useRef('');
  const cacheHitRef = useRef('miss');
  const responseLanguageRef = useRef(selectedLanguage || 'en');
  const abortControllerRef = useRef(null);
  const isFirstMessageRef = useRef(true);

  useEffect(() => {
    callbackRef.current = onAgentMessage;
  }, [onAgentMessage]);

  useEffect(() => {
    if (!initialSessionId || conversationIdRef.current === initialSessionId) return;

    // A new conversation must not inherit the previous response chain.
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    conversationIdRef.current = initialSessionId;
    previousResponseIdRef.current = '';
    agentNameRef.current = '';
    interactionIdRef.current = '';
    cacheHitRef.current = 'miss';
    responseLanguageRef.current = selectedLanguage || 'en';
    currentDeltaRef.current = '';
    setCurrentDelta('');
    setProgressLabel('');
    setSessionId(initialSessionId);
    setStatus('connected');
    setTextActive(true);
    isFirstMessageRef.current = true;
  }, [initialSessionId]);

  // Establishes a "session" in the HTTP sense: just mints a conversation_id
  // and flips status, since there's no persistent connection to open.
  const connect = useCallback(async () => {
    setStatus('connecting');

    if (!conversationIdRef.current) {
      conversationIdRef.current =
        (typeof crypto !== 'undefined' && crypto.randomUUID)
          ? crypto.randomUUID()
          : `conv-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      setSessionId(conversationIdRef.current);
    }

    setStatus('connected');
    setTextActive(true);
  }, [initialSessionId]);

  const disconnect = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setStatus('disconnected');
    setTextActive(false);
    currentDeltaRef.current = '';
    setCurrentDelta('');
    setProgressLabel('');
    setLoading?.(false);
  }, [setLoading]);

  useEffect(() => {
    return () => {
      disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Parses one SSE "data: {...}" line into a frame object, or null if not a data line.
  const parseSseLine = (line) => {
    if (!line.startsWith('data:')) return null;
    const jsonStr = line.slice(5).trim();
    if (!jsonStr) return null;
    try {
      return JSON.parse(jsonStr);
    } catch (err) {
      console.error('Failed to parse SSE frame:', jsonStr, err);
      return null;
    }
  };

  const handleFrame = (frame) => {
    if (Object.prototype.hasOwnProperty.call(frame, 'agent_name')) {
      agentNameRef.current =
        typeof frame.agent_name === 'string' && frame.agent_name.trim()
          ? frame.agent_name.trim()
          : null;
    }
    if (Object.prototype.hasOwnProperty.call(frame, 'interaction_id')) {
      interactionIdRef.current = frame.interaction_id ?? '';
    }
    if (Object.prototype.hasOwnProperty.call(frame, 'cache_hit')) {
      cacheHitRef.current = frame.cache_hit ?? 'miss';
    }
    if (Object.prototype.hasOwnProperty.call(frame, 'response_language')) {
      const language = String(frame.response_language || '').toLowerCase();
      responseLanguageRef.current = language === 'es' ? 'es' : 'en';
    }

    switch (frame.type) {
      case 'status': {
        const label = typeof frame.label === 'string' ? frame.label.trim() : '';
        if (label) setProgressLabel(label);
        break;
      }

      case 'meta':
        // Track response_id so the NEXT turn can send it as previous_response_id.
        previousResponseIdRef.current = frame.response_id || '';
        agentNameRef.current = frame.agent_name || '';
        if (frame.conversation_id) {
          conversationIdRef.current = frame.conversation_id;
          setSessionId(frame.conversation_id);
        }
        setStatus('streaming');
        break;

      case 'delta': {
        setProgressLabel('');
        const nextDelta = currentDeltaRef.current + (frame.content || frame.text || '');
        currentDeltaRef.current = nextDelta;
        setCurrentDelta(nextDelta);

        if (typeof callbackRef.current === 'function') {
          callbackRef.current(frame.content || frame.text || '', 'ai', {
            streaming: true,
            response_language: responseLanguageRef.current,
          });
        }
        setLoading?.(false);
        break;
      }

      case 'consent': {
        setProgressLabel('');
        // New frame type your WS code never had to handle.
        currentDeltaRef.current = '';
        setCurrentDelta('');
        const missingTools = Array.isArray(frame.missing_tools)
          ? frame.missing_tools
          : [];

        if (typeof callbackRef.current === 'function') {
          callbackRef.current(
            frame.agent_response || '',
            'ai',
            {
              streaming: false,
              link: frame.link || '',
              consentRequired: true,
              missingTools,
              cache_hit: cacheHitRef.current,
              response_language: responseLanguageRef.current,
            }
          );
        }
        setLoading?.(false);
        setStatus('connected');
        break;
      }

      case 'done': {
        setProgressLabel('');
        const agentText = (frame.agent_response || frame.text || currentDeltaRef.current || '').trim();
        currentDeltaRef.current = '';
        setCurrentDelta('');

        if (typeof callbackRef.current === 'function') {
          callbackRef.current(agentText, 'ai', {
            streaming: false,
            message_id: frame.response_id,
            ticketNumber: frame.ticket_number ?? null,
            link: frame.link || '',
            cache_hit: cacheHitRef.current,
            response_language: responseLanguageRef.current,
          });
        }
        previousResponseIdRef.current = frame.response_id || previousResponseIdRef.current;
        agentNameRef.current = frame.agent_name || agentNameRef.current;
        setLoading?.(false);
        setStatus('connected');
        break;
      }

      case 'error': {
        setProgressLabel('');
        const errorMsg = frame.error || 'Something went wrong while contacting the agent.';
        console.error('Agent Error:', errorMsg);
        currentDeltaRef.current = '';
        setCurrentDelta('');

        let userMessage =
          `⚠️ **Something went wrong while contacting the agent.** Please try again later.`;

        // Handle downstream 403 permission error
        if (
          errorMsg.includes('ForbiddenError') ||
          errorMsg.includes('does not have permissions') ||
          errorMsg.includes('"statusCode": 403') ||
          errorMsg.includes('"statusCode":403')
        ) {
          userMessage =
            `⚠️ **We're unable to complete your request because your account doesn't currently have the required access. Please contact your administrator for assistance.**`;
        }
        // Handle downstream 429 Too Many Requests
        else if (
          errorMsg.includes("'innerStatusCode': 429") ||
          errorMsg.includes('"innerStatusCode": 429') ||
          errorMsg.includes('"innerStatusCode":429') ||
          errorMsg.includes('Too Many Requests')
        ) {
          userMessage =
            `⚠️ **The service is currently experiencing high demand. Please try your request again in a few moments.**`;
        } else if (
          errorMsg
        ) {
          userMessage = errorMsg
        }

        if (typeof callbackRef.current === 'function') {
          callbackRef.current(
            userMessage,
            'ai',
            { streaming: false, error: true, response_language: responseLanguageRef.current }
          );
        }
        setLoading?.(false);
        setStatus('connected');
        break;
      }

      default:
        break;
    }
  };

  const sendMessage = async (text, requestedConversationId = null, options = {}) => {
    if (!text.trim()) {
      return;
    }
    const { reSubmit = false } = options; 

    const requestedId = typeof requestedConversationId === 'string'
      ? requestedConversationId.trim()
      : '';
    if (requestedId && requestedId !== conversationIdRef.current) {
      conversationIdRef.current = requestedId;
      setSessionId(requestedId);
      previousResponseIdRef.current = '';
      agentNameRef.current = '';
      interactionIdRef.current = null;
      cacheHitRef.current = 'miss';
      responseLanguageRef.current = selectedLanguage || 'en';
      isFirstMessageRef.current = true;
    }

    currentDeltaRef.current = '';
    setCurrentDelta('');
    setProgressLabel('');
    setLoading?.(true);

    if (status === 'disconnected') {
      await connect();
    }

    if (!reSubmit) {
      setMessages((prev) => [...prev, { id: Date.now(), role: 'user', text }]);
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;

    const outgoingInteractionId = interactionIdRef.current;
    const outgoingCacheHit = cacheHitRef.current;
    cacheHitRef.current = 'miss';
    const shouldCheckConsent = isFirstMessageRef.current && !reSubmit;
    isFirstMessageRef.current = false;
    try {
      console.log("interaction_id and cache_hit:", interactionIdRef.current, cacheHitRef.current);
      const response = await fetch(CHAT_ENDPOINT, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        credentials: 'include', // sends the session cookie to the BFF
        signal: controller.signal,
        body: JSON.stringify({
          user_message: text,
          agent_name: agentNameRef.current || '',
          user_selected_language: selectedLanguage,
          conversation_id: conversationIdRef.current,
          previous_response_id: previousResponseIdRef.current || '',
          interaction_id: interactionIdRef.current,
          cache_hit: outgoingCacheHit,
          re_submit: Boolean(reSubmit),
          check_consent: shouldCheckConsent,
        }),
      });
      if (response.status === 401) {
        await handleLogout();
        return;
      }

      if (!response.ok || !response.body) {
        const errText = await response.text().catch(() => '');
        throw new Error(`Backend error ${response.status}: ${errText}`);
      }

      setStatus('streaming');

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      // eslint-disable-next-line no-constant-condition
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        // SSE frames are separated by a blank line ("\n\n").
        let boundary;
        while ((boundary = buffer.indexOf('\n\n')) !== -1) {
          const rawEvent = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);

          // An SSE "event" can technically span multiple lines; join non-empty data: lines.
          const lines = rawEvent.split('\n');
          for (const line of lines) {
            const frame = parseSseLine(line.trim());
            if (frame) handleFrame(frame);
          }
        }
      }

      // Flush any trailing partial frame left in the buffer after stream end.
      if (buffer.trim()) {
        const frame = parseSseLine(buffer.trim());
        if (frame) handleFrame(frame);
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        console.log('Chat request aborted');
      } else {
        console.error('Chat request failed:', err);

        currentDeltaRef.current = '';
        setCurrentDelta('');
        setProgressLabel('');

        const errorMessage = err?.message || '';

        let userMessage =
          `⚠️ **Something went wrong while contacting the agent.** Please try again later.`;

        // Handle downstream 403 permission error
        if (
          errorMessage.includes('ForbiddenError') ||
          errorMessage.includes('does not have permissions') ||
          errorMessage.includes('"statusCode": 403') ||
          errorMessage.includes('"statusCode":403')
        ) {
          userMessage =
            `⚠️ **We’re unable to complete your request because your account doesn’t currently have the required access. Please contact your administrator for assistance.**`;
        }

        // Handle downstream 429 Too Many Requests
        else if (
          errorMessage.includes("'innerStatusCode': 429") ||
          errorMessage.includes('"innerStatusCode": 429') ||
          errorMessage.includes('"innerStatusCode":429') ||
          errorMessage.includes('Too Many Requests')
        ) {
          userMessage =
            `⚠️ **The service is currently experiencing high demand. Please try your request again in a few moments.**`;
        }

        if (typeof callbackRef.current === 'function') {
          callbackRef.current(
            userMessage,
            'ai',
            {
              streaming: false,
              error: true,
              response_language: responseLanguageRef.current
            }
          );
        }
      }

      setLoading?.(false);
      setStatus('connected');
      setProgressLabel('');
    } finally {
      abortControllerRef.current = null;
    }
  };

  const sendButtonAction = useCallback(async (text) => {
    if (!conversationIdRef.current) {
      await connect();
    }

    setLoading?.(true);
    setStatus('streaming');

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const response = await fetch(BUTTON_ENDPOINT, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream',
        },
        credentials: 'include',
        signal: controller.signal,
        body: JSON.stringify({
          agent_name: agentNameRef.current || '',
          cache_hit: cacheHitRef.current || 'miss',
          conversation_id: conversationIdRef.current || sessionId || '',
          interaction_id: interactionIdRef.current || '',
          previous_response_id: previousResponseIdRef.current || '',
          check_consent: false,
          user_message: text,
          user_selected_language: selectedLanguage || 'en',
        }),
      });

      if (response.status === 401) {
        await handleLogout();
        return;
      }

      if (!response.ok || !response.body) {
        const errorText = await response.text().catch(() => '');
        throw new Error(`Button API error ${response.status}: ${errorText}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');

        let boundary;
        while ((boundary = buffer.indexOf('\n\n')) !== -1) {
          const rawEvent = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);

          const lines = rawEvent.split('\n');
          for (const line of lines) {
            const frame = parseSseLine(line.trim());
            if (frame) handleFrame(frame);
          }
        }
      }

      buffer = buffer.trim();
      if (buffer) {
        for (const line of buffer.split('\n')) {
          const frame = parseSseLine(line.trim());
          if (frame) handleFrame(frame);
        }
      }

      return null;
    } finally {
      abortControllerRef.current = null;
      setLoading?.(false);
      setStatus('connected');
    }
  }, [connect, handleLogout, selectedLanguage, sessionId]);

  // Replaces the old WS "stop" message; aborts the in-flight fetch/stream.
  const stop = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    currentDeltaRef.current = '';
    setCurrentDelta('');
    setLoading?.(false);
    setStatus('connected');
    setProgressLabel('');
  }, [setLoading]);

  const updateConversationContext = useCallback((payload) => {
    // A successful ticket lookup is served from the ticket API's result cache.
    cacheHitRef.current = 'hit';

    const candidates = [
      payload,
      payload?.response,
      payload?.metadata,
      payload?.data,
    ].filter((value) => value && typeof value === 'object');
    const getReturnedValue = (...keys) => {
      for (const candidate of candidates) {
        for (const key of keys) {
          const value = candidate[key];
          if (typeof value === 'string' && value.trim()) return value.trim();
        }
      }
      return '';
    };

    const conversationId = getReturnedValue('conversation_id', 'conversationId');
    const interactionId = getReturnedValue('interaction_id', 'interactionId');
    const previousResponseId = getReturnedValue(
      'previous_response_id',
      'response_id',
      'responseId',
    );

    if (conversationId) {
      conversationIdRef.current = conversationId;
      setSessionId(conversationId);
    }
    if (interactionId) interactionIdRef.current = interactionId;
    if (previousResponseId) previousResponseIdRef.current = previousResponseId;
  }, []);

  return {
    messages,
    currentDelta,
    progressLabel,
    sendMessage,
    sendButtonAction,
    status,
    sessionId,
    isTextActive,
    setTextActive,
    getConversationId: () => conversationIdRef.current || '',
    getInteractionId: () => interactionIdRef.current || '',
    getPreviousResponseId: () => previousResponseIdRef.current || '',
    updateConversationContext,
    reconnect: connect,
    stop,
  };
};

export default useTextAgent;