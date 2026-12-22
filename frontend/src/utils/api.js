const API_BASE = "";

export function isRememberMeEnabled() {
  try {
    return localStorage.getItem("jee_remember_me") !== "false";
  } catch (_) {
    return true;
  }
}

export function setRememberMePreference(enabled) {
  try {
    localStorage.setItem("jee_remember_me", enabled ? "true" : "false");
    const activeToken = sessionStorage.getItem("jee_rivals_token") || localStorage.getItem("jee_rivals_token");
    if (enabled && activeToken) {
      localStorage.setItem("jee_rivals_token", activeToken);
    } else if (!enabled) {
      localStorage.removeItem("jee_rivals_token");
    }
  } catch (_) {}
}

export function getToken() {
  try {
    // 1. Tab-scoped session token
    const sessionToken = sessionStorage.getItem("jee_rivals_token");
    if (sessionToken) return sessionToken;

    // 2. Persistent localStorage token (guarantees staying logged in across tabs/refreshes)
    const localToken = localStorage.getItem("jee_rivals_token");
    if (localToken) return localToken;

    return "";
  } catch (_) {
    return "";
  }
}

export function setToken(token, rememberMe = true) {
  try {
    if (token) {
      sessionStorage.setItem("jee_rivals_token", token);
      if (rememberMe) {
        localStorage.setItem("jee_rivals_token", token);
        localStorage.setItem("jee_remember_me", "true");
      } else {
        localStorage.removeItem("jee_rivals_token");
        localStorage.setItem("jee_remember_me", "false");
      }
    } else {
      purgeUserSessionArtifacts();
    }
  } catch (_) {}
}

export function purgeUserSessionArtifacts() {
  try {
    sessionStorage.clear();
    const toRemove = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (
        k &&
        (k.startsWith("jee_active_") ||
         k.startsWith("jee_mock_test_progress_") ||
         k.startsWith("jee_reported_in_test_") ||
         k.startsWith("jee_user_learnt_chapters") ||
         k.startsWith("jee_seen_toast_ids") ||
         k === "jee_rivals_token" ||
         k === "jee_rivals_user")
      ) {
        toRemove.push(k);
      }
    }
    toRemove.forEach((k) => localStorage.removeItem(k));
  } catch (_) {}
}

export function getCachedUser() {
  try {
    const sessionUser = sessionStorage.getItem("jee_rivals_user");
    if (sessionUser) return JSON.parse(sessionUser);
    const localUser = localStorage.getItem("jee_rivals_user");
    return localUser ? JSON.parse(localUser) : null;
  } catch (_) {
    return null;
  }
}

export function setCachedUser(user, force = false) {
  try {
    if (user) {
      const existing = force ? null : getCachedUser();
      let protectedUser = user;
      if (existing && existing.id === user.id) {
        // High-watermark safeguard on client side: never allow Elo or RP rollback
        const highElo = Math.max(Number(existing.overall_elo) || 1200, Number(user.overall_elo) || 1200);
        const highRP = Math.max(Number(existing.weekly_rp) || 0, Number(user.weekly_rp) || 0);
        const highSolved = Math.max(Number(existing.total_solved) || 0, Number(user.total_solved) || 0);
        protectedUser = {
          ...user,
          overall_elo: highElo,
          weekly_rp: highRP,
          total_solved: highSolved
        };
      }
      sessionStorage.setItem("jee_rivals_user", JSON.stringify(protectedUser));
      if (isRememberMeEnabled()) {
        localStorage.setItem("jee_rivals_user", JSON.stringify(protectedUser));
      } else {
        localStorage.removeItem("jee_rivals_user");
      }
    } else {
      sessionStorage.removeItem("jee_rivals_user");
      localStorage.removeItem("jee_rivals_user");
    }
  } catch (_) {}
}

export function getSavedAccounts() {
  try {
    const raw = localStorage.getItem("jee_saved_accounts");
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list : [];
  } catch (_) {
    return [];
  }
}

export function recordSavedAccount(user, token = null, pin = null) {
  if (!user || !user.username) return;
  try {
    const activeToken = token || getToken();
    const list = getSavedAccounts();
    const existing = list.find((a) => a.username?.toLowerCase() === user.username?.toLowerCase());
    const preservedToken = activeToken || existing?.token || "";
    const preservedPin = pin || existing?.pin || "";
    const highElo = Math.max(Number(existing?.overall_elo) || 1200, Number(user.overall_elo) || 1200);
    const filtered = list.filter(
      (a) => a.username?.toLowerCase() !== user.username?.toLowerCase()
    );
    filtered.unshift({
      id: user.id,
      username: user.username,
      avatar_id: user.avatar_id || "flame",
      avatar_image_url: user.avatar_image_url || existing?.avatar_image_url || null,
      overall_elo: Math.round(highElo),
      current_division: user.current_division || "BRONZE",
      title: user.title || "JEE Aspirant",
      token: preservedToken,
      pin: preservedPin,
      lastActive: new Date().toISOString()
    });
    localStorage.setItem("jee_saved_accounts", JSON.stringify(filtered.slice(0, 10)));
    localStorage.setItem("jee_saved_username", user.username);
  } catch (_) {}
}

export function removeSavedAccount(username) {
  if (!username) return;
  try {
    const list = getSavedAccounts();
    const filtered = list.filter(
      (a) => a.username?.toLowerCase() !== username?.toLowerCase()
    );
    localStorage.setItem("jee_saved_accounts", JSON.stringify(filtered));
  } catch (_) {}
}

export async function switchSavedAccount(username) {
  const list = getSavedAccounts();
  const acc = list.find((a) => a.username?.toLowerCase() === username?.toLowerCase());
  if (!acc) {
    throw new Error(`Profile '${username}' not found on this device.`);
  }

  // 1. Try saved token first
  if (acc.token) {
    try {
      setToken(acc.token, true);
      const me = await api.auth.getMe();
      setCachedUser(me);
      recordSavedAccount(me, acc.token, acc.pin);
      try {
        localStorage.setItem("jee_saved_username", me.username);
      } catch (_) {}
      return me;
    } catch (err) {
      const msgLower = (err?.message || "").toLowerCase();
      if (
        err?.status === 404 ||
        msgLower.includes("deleted") ||
        msgLower.includes("does not exist anymore") ||
        msgLower.includes("account not found")
      ) {
        removeSavedAccount(acc.username);
        throw err;
      }
      // Session expired, attempt auto-heal via saved PIN
    }
  }

  // 2. Try saved PIN if token expired or container restarted
  if (acc.pin) {
    try {
      const resp = await api.auth.login(acc.username, acc.pin);
      setToken(resp.token, true);
      setCachedUser(resp.user);
      recordSavedAccount(resp.user, resp.token, acc.pin);
      try {
        localStorage.setItem("jee_saved_username", resp.user.username);
      } catch (_) {}
      return resp.user;
    } catch (err) {
      if (err?.status === 404 || err?.message?.toLowerCase().includes("deleted") || err?.message?.includes("not found")) {
        removeSavedAccount(acc.username);
      }
      throw err;
    }
  }

  throw new Error(`Session expired for ${username}. Please enter your PIN to sign in.`);
}

async function request(path, options = {}) {
  const token = getToken();
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let errorDetail = "An unexpected error occurred";
    try {
      const rawText = await res.text();
      try {
        const data = JSON.parse(rawText);
        if (typeof data.detail === "string") {
          errorDetail = data.detail;
        } else if (Array.isArray(data.detail)) {
          errorDetail = data.detail.map((d) => (typeof d === "string" ? d : d.msg || JSON.stringify(d))).join(", ");
        } else if (data.detail && typeof data.detail === "object") {
          errorDetail = data.detail.message || JSON.stringify(data.detail);
        } else if (data.message) {
          errorDetail = data.message;
        } else if (data.error) {
          errorDetail = data.error;
        }
      } catch (_) {
        if (rawText && rawText.trim().length > 0 && rawText.length < 300) {
          errorDetail = rawText.trim();
        } else if (res.statusText) {
          errorDetail = res.statusText;
        }
      }
    } catch (_) {
      errorDetail = res.statusText || errorDetail;
    }
    const err = new Error(errorDetail);
    err.status = res.status;
    const detailLower = (errorDetail || "").toLowerCase();
    if (res.status === 404 && (errorDetail.includes("does not exist anymore") || errorDetail.includes("The requested application does not exist anymore"))) {
      purgeUserSessionArtifacts();
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("jee:ghost_404", { detail: errorDetail }));
      }
    } else if (
      res.status === 401 &&
      token &&
      (detailLower.includes("permanently deleted") || detailLower.includes("user account not found"))
    ) {
      const staleUser = getCachedUser();
      if (staleUser?.username) {
        removeSavedAccount(staleUser.username);
      }
      setToken(null);
      setCachedUser(null);
    }
    throw err;
  }

  const contentType = (res.headers.get("content-type") || "").toLowerCase();
  if (contentType.includes("application/json")) {
    return res.json();
  }

  const rawBody = await res.text();
  if (rawBody.trim().startsWith("<")) {
    throw new Error(`Server returned HTML instead of JSON for '${path}'. The service may be restarting or the endpoint was not found.`);
  }
  try {
    return JSON.parse(rawBody);
  } catch (_) {
    return rawBody;
  }
}

const _CLIENT_PROFILE_CACHE = new Map();

export function getCachedProfile(username) {
  if (!username) return null;
  const key = String(username).trim().toLowerCase();
  const entry = _CLIENT_PROFILE_CACHE.get(key);
  if (!entry) return null;
  // Cache for 30 seconds
  if (Date.now() - entry.time > 30000) {
    _CLIENT_PROFILE_CACHE.delete(key);
    return null;
  }
  return entry.data;
}

export function setCachedProfile(username, data) {
  if (!username || !data) return;
  const key = String(username).trim().toLowerCase();
  _CLIENT_PROFILE_CACHE.set(key, { time: Date.now(), data });
}

export function invalidateCachedProfile(username) {
  if (username) {
    _CLIENT_PROFILE_CACHE.delete(String(username).trim().toLowerCase());
  } else {
    _CLIENT_PROFILE_CACHE.clear();
  }
}

export const api = {
  auth: {
    login: (username, pin) =>
      request("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, pin }),
      }),
    register: (username, pin, avatar_id = "default") =>
      request("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({ username, pin, avatar_id }),
      }),
    getMe: () => request("/api/auth/me"),
    updateProfile: (data) =>
      request("/api/auth/profile", {
        method: "POST",
        body: JSON.stringify(data),
      }).then((res) => {
        invalidateCachedProfile();
        return res;
      }),
    updateLearntChapters: (chapters) =>
      request("/api/auth/learnt-chapters", {
        method: "PUT",
        body: JSON.stringify({ chapters }),
      }).then((res) => {
        invalidateCachedProfile();
        return res;
      }),
    updateDailyGoal: (goal) =>
      request("/api/auth/daily-goal", {
        method: "PUT",
        body: JSON.stringify({ goal }),
      }),
    changeUsername: (new_username) =>
      request("/api/auth/change-username", {
        method: "POST",
        body: JSON.stringify({ new_username }),
      }),
    changePin: (current_pin, new_pin) =>
      request("/api/auth/change-pin", {
        method: "POST",
        body: JSON.stringify({ current_pin, new_pin }),
      }),
    updateChatSettings: (chat_settings) =>
      request("/api/auth/chat-settings", {
        method: "POST",
        body: JSON.stringify({ chat_settings }),
      }),
    resetData: async () => {
      const res = await request("/api/auth/reset-data", {
        method: "POST",
      });
      invalidateCachedProfile();
      if (res?.user) {
        setCachedUser(res.user, true);
        recordSavedAccount(res.user);
      }
      return res;
    },
    deleteAccount: async (pin, confirmation = "DELETE") => {
      const res = await request("/api/auth/delete-account", {
        method: "POST",
        body: JSON.stringify({ pin, confirmation }),
      });
      invalidateCachedProfile();
      purgeUserSessionArtifacts();
      return res;
    },
  },
  questions: {
    getChapters: () => request("/api/questions/chapters"),
    getMasterSyllabus: () => request("/api/questions/syllabus/master"),
    getDaily: () => request("/api/questions/daily"),
    getRandom: (params = {}) => {
      const q = new URLSearchParams(params).toString();
      return request(`/api/questions/random?${q}`);
    },
    getSolution: (id) => request(`/api/questions/${id}/solution`),
    deriveSolution: (id, force = false) =>
      request(`/api/questions/${id}/derive?force=${force}`, {
        method: "POST",
      }),
    report: (id, data) =>
      request(`/api/questions/${id}/report`, {
        method: "POST",
        body: JSON.stringify(data),
      }),
    voteReport: (reportId, vote) =>
      request(`/api/questions/reports/${reportId}/vote`, {
        method: "POST",
        body: JSON.stringify({ vote }),
      }),
    getRoomReports: (roomCode) =>
      request(`/api/questions/reports/room/${encodeURIComponent(roomCode)}`),
    getLinkedSuggestions: (chapters) =>
      request("/api/questions/linked-suggestions", {
        method: "POST",
        body: JSON.stringify({ chapters: chapters || [] }),
      }),
    getReports: (params = {}) => {
      let q = "";
      if (typeof params === "string") {
        q = params ? `?status=${encodeURIComponent(params)}` : "";
      } else if (params && typeof params === "object") {
        const queryParams = new URLSearchParams();
        if (params.status) queryParams.set("status", params.status);
        if (params.reporter_id) queryParams.set("reporter_id", params.reporter_id);
        if (params.limit) queryParams.set("limit", params.limit);
        const qs = queryParams.toString();
        q = qs ? `?${qs}` : "";
      }
      return request(`/api/questions/reports/all${q}`);
    },
    getReportSummary: () => request("/api/questions/reports/summary"),
    getQuarantined: () => request("/api/questions/quarantined/all"),
    quarantine: (id) =>
      request(`/api/questions/${id}/quarantine`, {
        method: "POST",
      }),
    dismissReport: (id) =>
      request(`/api/questions/${id}/dismiss`, {
        method: "POST",
      }),
    restore: (id) =>
      request(`/api/questions/${id}/restore`, {
        method: "POST",
      }),
    fixKey: (id, data) =>
      request(`/api/questions/${id}/fix-key`, {
        method: "POST",
        body: JSON.stringify(data),
      }),
  },

  rooms: {
    getOpen: () => request("/api/rooms/public/open"),
    startDailyWeaknessTest: () =>
      request("/api/rooms/daily-weakness-test", { method: "POST" }),
    create: (data) =>
      request("/api/rooms/create", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    join: (code, passcode = null) =>
      request("/api/rooms/join", {
        method: "POST",
        body: JSON.stringify({ code, passcode }),
      }),
    get: (code) => request(`/api/rooms/${code}`),
    getDetails: (code) => request(`/api/rooms/${code}`),
    leave: (code) =>
      request(`/api/rooms/${code}/leave`, {
        method: "POST",
      }),
    transferHost: (code, new_host_id) =>
      request(`/api/rooms/${code}/transfer_host`, {
        method: "POST",
        body: JSON.stringify({ new_host_id }),
      }),
    claimHost: (code) =>
      request(`/api/rooms/${code}/claim_host`, {
        method: "POST",
      }),
    removePlayer: (code, user_id) =>
      request(`/api/rooms/${code}/remove_player`, {
        method: "POST",
        body: JSON.stringify({ user_id }),
      }),
    start: (code) =>
      request(`/api/rooms/${code}/start`, {
        method: "POST",
      }),
    submit: (code, data) =>
      request(`/api/rooms/${code}/submit`, {
        method: "POST",
        body: JSON.stringify(data),
      }),
    submitBulk: (code, answers, total_time_seconds, question_times = null, timeline = null) =>
      request(`/api/rooms/${code}/submit_bulk`, {
        method: "POST",
        body: JSON.stringify({ answers, total_time_seconds, question_times, timeline }),
      }),
    results: async (code, force = false) => {
      const cleanCode = (code || "").trim().toUpperCase();
      const cacheKey = `jee_cached_results_${cleanCode}`;
      if (!force) {
        try {
          const stored = sessionStorage.getItem(cacheKey);
          if (stored) {
            const parsed = JSON.parse(stored);
            if (parsed && (parsed.questions?.length || parsed.participants?.length)) {
              request(`/api/rooms/${cleanCode}/results`)
                .then((fresh) => {
                  try {
                    sessionStorage.setItem(cacheKey, JSON.stringify(fresh));
                    if (typeof window !== "undefined") {
                      window.dispatchEvent(new CustomEvent("jee:results_updated", { detail: { code: cleanCode, data: fresh } }));
                    }
                  } catch (_) {}
                })
                .catch(() => {});
              return parsed;
            }
          }
        } catch (_) {}
      }
      const res = await request(`/api/rooms/${cleanCode}/results`);
      try {
        sessionStorage.setItem(cacheKey, JSON.stringify(res));
      } catch (_) {}
      return res;
    },
    invalidateCachedResults: (code) => {
      try {
        const cleanCode = (code || "").trim().toUpperCase();
        sessionStorage.removeItem(`jee_cached_results_${cleanCode}`);
      } catch (_) {}
    },
    getMyHistory: () => request("/api/rooms/my/history"),
    getUserHistory: (username) => request(`/api/rooms/user/${encodeURIComponent(username)}/history`),
    getActive: () => request("/api/rooms/user/active"),
    classifyCumulative: (chapters = null, subjects = null, pinned_recent_chapters = null) =>
      request("/api/rooms/classify-cumulative", {
        method: "POST",
        body: JSON.stringify({ chapters, subjects, pinned_recent_chapters }),
      }),
    delete: async (code) => {
      const cleanCode = (code || "").trim().toUpperCase();
      try {
        sessionStorage.removeItem(`jee_cached_results_${cleanCode}`);
      } catch (_) {}
      return request(`/api/rooms/${cleanCode}`, {
        method: "DELETE",
      });
    },
    forfeit: (code) =>
      request(`/api/rooms/${code}/forfeit`, {
        method: "POST",
      }),
  },
  leaderboards: {
    getWeekly: (limit = 50) => request(`/api/leaderboards/weekly?limit=${limit}`),
    getElo: (subject = "overall", limit = 50) =>
      request(`/api/leaderboards/elo?subject=${subject}&limit=${limit}`),
    getDivisionDetails: () => request("/api/leaderboards/division/me"),
    getProfile: (username, force = false) => {
      const key = (username || "").toLowerCase();
      if (!force) {
        const cached = getCachedProfile(key);
        if (cached) {
          return Promise.resolve(cached);
        }
      }
      return request(
        `/api/leaderboards/profile/${encodeURIComponent(username)}${force ? "?force=true" : ""}`
      ).then((res) => {
        setCachedProfile(key, res);
        return res;
      });
    },
    updateProfile: (data) =>
      request("/api/leaderboards/profile/me", {
        method: "PUT",
        body: JSON.stringify(data),
      }).then((res) => {
        invalidateCachedProfile();
        return res;
      }),
  },
  friends: {
    getAll: () => request('/api/friends'),
    getLeaderboard: (sortBy = 'elo') => request(`/api/friends/leaderboard?sort_by=${sortBy}`),
    add: (username) =>
      request('/api/friends/request', {
        method: 'POST',
        body: JSON.stringify({ username }),
      }),
    remove: (friendId) =>
      request(`/api/friends/${friendId}`, {
        method: 'DELETE',
      }),
    getRequests: () => request('/api/friends/requests'),
    respondRequest: (senderId, accept) =>
      request(`/api/friends/requests/${senderId}/respond`, {
        method: 'POST',
        body: JSON.stringify({ accept }),
      }),
    cancelRequest: (targetId) =>
      request(`/api/friends/requests/${targetId}/cancel`, {
        method: 'DELETE',
      }),
    getNotifications: () => request('/api/friends/notifications'),
    search: (query) => request(`/api/friends/search?q=${encodeURIComponent(query)}`),
    challenge: (friendId, options = {}) =>
      request(`/api/friends/${friendId}/challenge`, {
        method: 'POST',
        body: JSON.stringify(options),
      }),
    getChallenges: () => request('/api/friends/challenges'),
    respondChallenge: (challengeId, accept) =>
      request(`/api/friends/challenges/${challengeId}/respond`, {
        method: 'POST',
        body: JSON.stringify({ accept }),
      }),
    markNotificationRead: (id) =>
      request(`/api/friends/notifications/${id}/read`, {
        method: 'POST',
      }),
    markAllNotificationsRead: (scope = 'alerts') =>
      request(`/api/friends/notifications/read-all?scope=${encodeURIComponent(scope)}`, {
        method: 'POST',
      }),
    getConversations: () => request('/api/friends/conversations'),
    getChatHistory: (friendId) => request(`/api/friends/chat/${friendId}`),
    sendMessage: (friendId, message, metadata = null) =>
      request(`/api/friends/chat/${friendId}`, {
        method: 'POST',
        body: JSON.stringify({ message, message_type: 'TEXT', metadata }),
      }),
    sendChatChallenge: (friendId, options = {}) =>
      request(`/api/friends/chat/${friendId}/challenge`, {
        method: 'POST',
        body: JSON.stringify(options),
      }),
    respondChatChallenge: (challengeId, accept) =>
      request(`/api/friends/chat/challenge/${challengeId}/respond`, {
        method: 'POST',
        body: JSON.stringify({ accept }),
      }),
  },
  tournaments: {
    getAll: (status = null) => request(`/api/tournaments${status ? `?status_filter=${status}` : ''}`),
    get: (id) => request(`/api/tournaments/${id}`),
    create: (data) =>
      request('/api/tournaments', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    join: (id, passcode = null) =>
      request(`/api/tournaments/${id}/join`, {
        method: 'POST',
        body: JSON.stringify({ passcode }),
      }),
    leave: (id) =>
      request(`/api/tournaments/${id}/leave`, {
        method: 'POST',
      }),
    start: (id) =>
      request(`/api/tournaments/${id}/start`, {
        method: 'POST',
      }),
    simulateMatch: (tournamentId, matchId, winnerPlayerNum = 1) =>
      request(`/api/tournaments/${tournamentId}/matches/${matchId}/simulate?winner_player_num=${winnerPlayerNum}`, {
        method: 'POST',
      }),
  },
  adaptive: {
    start: (data) =>
      request('/api/adaptive/start', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    submit: (sessionId, data) =>
      request(`/api/adaptive/${sessionId}/submit`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    finish: (sessionId) =>
      request(`/api/adaptive/${sessionId}/finish`, {
        method: 'POST',
      }),
    getStats: () => request('/api/adaptive/stats'),
    getActive: () => request('/api/adaptive/active'),
    getSession: (sessionId) => request(`/api/adaptive/${sessionId}`),
    cancel: (sessionId) =>
      request(`/api/adaptive/${sessionId}/cancel`, {
        method: 'POST',
      }),
    skip: (sessionId) =>
      request(`/api/adaptive/${sessionId}/skip`, {
        method: 'POST',
      }),
    cancelActive: () =>
      request('/api/adaptive/cancel-active', {
        method: 'POST',
      }),
  },
  updates: {
    getAll: () => request('/api/updates'),
    getLatest: () => request('/api/updates/latest'),
    markRead: (id) =>
      request(`/api/updates/${id}/read`, {
        method: 'POST',
      }),
    markAllRead: () =>
      request('/api/updates/mark-all-read', {
        method: 'POST',
      }),
    publish: (data) =>
      request('/api/updates/publish', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
  },
  mastery: {
    getChapters: async () => {
      const cacheKey = "jee_cached_mastery_chapters";
      try {
        const stored = sessionStorage.getItem(cacheKey);
        if (stored) {
          const parsed = JSON.parse(stored);
          if (parsed && Array.isArray(parsed.chapters) && parsed.chapters.length > 0) {
            request('/api/mastery/chapters')
              .then((fresh) => {
                try { sessionStorage.setItem(cacheKey, JSON.stringify(fresh)); } catch (_) {}
              })
              .catch(() => {});
            return parsed;
          }
        }
      } catch (_) {}
      const res = await request('/api/mastery/chapters');
      try { sessionStorage.setItem(cacheKey, JSON.stringify(res)); } catch (_) {}
      return res;
    },
    getRadar: () => request('/api/mastery/radar'),
    getGraveyard: () => request('/api/mastery/graveyard'),
    toggleBookmark: (questionId, notes = '') =>
      request('/api/mastery/bookmark', {
        method: 'POST',
        body: JSON.stringify({ question_id: questionId, notes }),
      }),
    removeFromGraveyard: (questionId) =>
      request(`/api/mastery/graveyard/${questionId}`, {
        method: 'DELETE',
      }),
    reDuel: (questionIds = null, count = 5) =>
      request('/api/mastery/re-duel', {
        method: 'POST',
        body: JSON.stringify({ question_ids: questionIds, count }),
      }),
  },
  streaks: {
    getMe: () => request('/api/streaks/me'),
    checkIn: () => request('/api/streaks/check-in', { method: 'POST' }),
    buyFreeze: () => request('/api/streaks/buy-freeze', { method: 'POST' }),
  },
  assignments: {
    getActive: () => request('/api/assignments/active'),
    generate: (batchType = 'DAILY', forceNew = false, learntChapters = null) =>
      request('/api/assignments/generate', {
        method: 'POST',
        body: JSON.stringify({
          batch_type: batchType,
          force_new: forceNew,
          learnt_chapters: learntChapters
        }),
      }),
    getHistory: (limit = 20) => request(`/api/assignments/history?limit=${limit}`),
    getInsights: () => request('/api/assignments/insights'),
    getIntelligence: () => request('/api/assignments/intelligence'),
    updateLectureStatus: (chapter, status) =>
      request('/api/assignments/lecture-status', {
        method: 'PUT',
        body: JSON.stringify({ chapter, status }),
      }),
    getById: (id) => request(`/api/assignments/${id}`),
    submitReflection: (assignmentId, questionId, reflectionData) =>
      request(`/api/assignments/${assignmentId}/reflect/${questionId}`, {
        method: 'POST',
        body: JSON.stringify(reflectionData),
      }),
    complete: (assignmentId) =>
      request(`/api/assignments/${assignmentId}/complete`, {
        method: 'POST',
      }),
    delete: (assignmentId) =>
      request(`/api/assignments/${assignmentId}`, {
        method: 'DELETE',
      }),
    leave: (assignmentId) =>
      request(`/api/assignments/${assignmentId}/leave`, {
        method: 'POST',
      }),
    reset: (assignmentId) =>
      request(`/api/assignments/${assignmentId}/reset`, {
        method: 'POST',
      }),
  },
  scheduledTests: {
    getCatalog: () => request('/api/scheduled-tests/catalog'),
    getAspirants: () => request('/api/scheduled-tests/aspirants'),
    create: (payload) =>
      request('/api/scheduled-tests/create', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    start: (testId) =>
      request(`/api/scheduled-tests/${testId}/start`, {
        method: 'POST',
      }),
    publishResults: (testId, published) =>
      request(`/api/scheduled-tests/${testId}/publish-results`, {
        method: 'POST',
        body: JSON.stringify({ published }),
      }),
    getLeaderboard: (testId) =>
      request(`/api/scheduled-tests/${testId}/leaderboard`),
    getPaper: (testId) =>
      request(`/api/scheduled-tests/${testId}/paper`),
    delete: (testId) =>
      request(`/api/scheduled-tests/${testId}`, {
        method: 'DELETE',
      }),
    extendDeadline: (testId, payload) =>
      request(`/api/scheduled-tests/${testId}/extend-deadline`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
  },
};

