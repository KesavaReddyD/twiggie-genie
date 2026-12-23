(() => {
  "use strict";

  const TOKEN_KEY = "twiggy_token";
  const SESSION_KEY = "twiggy_session_id";
  const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED"]);

  let token = localStorage.getItem(TOKEN_KEY) || "";
  let sessionId = sessionStorage.getItem(SESSION_KEY) || null;
  let sending = false;
  let orderPollTimer = null;

  // Elements
  const authView = document.getElementById("auth-view");
  const appView = document.getElementById("app-view");
  const authError = document.getElementById("auth-error");
  const tabLogin = document.getElementById("tab-login");
  const tabSignup = document.getElementById("tab-signup");
  const loginForm = document.getElementById("login-form");
  const signupForm = document.getElementById("signup-form");

  const profilePill = document.getElementById("profile-pill");
  const btnNewChat = document.getElementById("btn-new-chat");
  const btnLogout = document.getElementById("btn-logout");
  const messagesEl = document.getElementById("messages");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const btnSend = document.getElementById("btn-send");
  const cartBody = document.getElementById("cart-body");
  const ordersBody = document.getElementById("orders-body");

  function showAuthError(msg) {
    authError.textContent = msg;
    authError.classList.remove("hidden");
  }

  function clearAuthError() {
    authError.textContent = "";
    authError.classList.add("hidden");
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  async function apiFetch(path, options = {}) {
    const headers = Object.assign({}, options.headers || {});
    if (token) headers["Authorization"] = "Bearer " + token;
    if (options.body && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    return fetch(path, Object.assign({}, options, { headers }));
  }

  function switchAuthTab(mode) {
    clearAuthError();
    const isLogin = mode === "login";
    tabLogin.classList.toggle("active", isLogin);
    tabSignup.classList.toggle("active", !isLogin);
    loginForm.classList.toggle("hidden", !isLogin);
    signupForm.classList.toggle("hidden", isLogin);
  }

  tabLogin.addEventListener("click", () => switchAuthTab("login"));
  tabSignup.addEventListener("click", () => switchAuthTab("signup"));

  function setAuth(newToken) {
    token = newToken;
    if (newToken) {
      localStorage.setItem(TOKEN_KEY, newToken);
    } else {
      localStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(SESSION_KEY);
      sessionId = null;
    }
  }

  function stopPolling() {
    if (orderPollTimer) {
      clearInterval(orderPollTimer);
      orderPollTimer = null;
    }
  }

  function showAuth() {
    stopPolling();
    appView.classList.add("hidden");
    authView.classList.remove("hidden");
  }

  async function showApp() {
    const meRes = await apiFetch("/api/me");
    if (!meRes.ok) {
      setAuth("");
      showAuth();
      return;
    }
    const me = await meRes.json();
    const p = me.profile;
    const alg = p.allergens && p.allergens.length ? "no " + p.allergens.join(", ") : "no allergens";
    profilePill.textContent = `${p.city} · ${p.diet} · ${alg} · ₹${p.budget}`;

    authView.classList.add("hidden");
    appView.classList.remove("hidden");

    if (messagesEl.childElementCount === 0) {
      addMessage(
        "assistant",
        "Hi! I'm Genie. Tell me what you're craving (budget, spice, ETA) and I'll find safe options."
      );
    }
    await Promise.all([refreshCart(), refreshOrders()]);
  }

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAuthError();
    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showAuthError(data.error ? data.error.message : "Login failed.");
      return;
    }
    setAuth(data.token);
    messagesEl.textContent = "";
    await showApp();
  });

  signupForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAuthError();
    const allergens = Array.from(
      signupForm.querySelectorAll('input[name="allergen"]:checked')
    ).map((cb) => cb.value);
    const payload = {
      name: document.getElementById("su-name").value.trim(),
      email: document.getElementById("su-email").value.trim(),
      password: document.getElementById("su-password").value,
      city: document.getElementById("su-city").value,
      diet: document.getElementById("su-diet").value,
      address_line: document.getElementById("su-address").value.trim() || null,
      budget: parseInt(document.getElementById("su-budget").value, 10) || 500,
      allergens,
    };
    const res = await fetch("/api/auth/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showAuthError(data.error ? data.error.message : "Sign up failed.");
      return;
    }
    setAuth(data.token);
    messagesEl.textContent = "";
    await showApp();
  });

  btnLogout.addEventListener("click", async () => {
    await apiFetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    setAuth("");
    messagesEl.textContent = "";
    showAuth();
  });

  btnNewChat.addEventListener("click", () => {
    sessionId = null;
    sessionStorage.removeItem(SESSION_KEY);
    messagesEl.textContent = "";
    addMessage(
      "assistant",
      "Started a new chat. What would you like to order?"
    );
  });

  function scrollToBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function addMessage(role, text) {
    const bubble = el("div", "msg " + role, text);
    messagesEl.appendChild(bubble);
    scrollToBottom();
    return bubble;
  }

  function createToolCard(id, name, args) {
    const details = el("details", "tool-card");
    details.dataset.toolId = id;
    const summary = el("summary", "", `▸ ${name} …`);
    const pre = el("pre", "", JSON.stringify({ arguments: args }, null, 2));
    details.appendChild(summary);
    details.appendChild(pre);
    messagesEl.appendChild(details);
    scrollToBottom();
    return { details, summary, pre, args };
  }

  function updateToolCard(card, data) {
    card.details.classList.remove("ok", "err", "blocked");
    if (data.blocked) {
      card.details.classList.add("blocked");
      card.summary.textContent = `▸ ${data.name} ⚠ blocked`;
    } else if (data.ok) {
      card.details.classList.add("ok");
      card.summary.textContent = `▸ ${data.name} ✓`;
    } else {
      card.details.classList.add("err");
      card.summary.textContent = `▸ ${data.name} ✗`;
    }
    const body = { arguments: card.args };
    if (data.ok) body.result = data.result;
    else body.error = data.error;
    card.pre.textContent = JSON.stringify(body, null, 2);
  }

  function renderCart(cart) {
    cartBody.textContent = "";
    if (!cart || !cart.items || cart.items.length === 0) {
      cartBody.classList.add("muted");
      cartBody.textContent = "Your cart is empty.";
      return;
    }
    cartBody.classList.remove("muted");
    if (cart.restaurant) {
      cartBody.appendChild(el("div", "cart-restaurant", cart.restaurant.name));
    }
    for (const item of cart.items) {
      const row = el("div", "cart-item");
      row.appendChild(el("span", "", `${item.quantity}x ${item.name}`));
      row.appendChild(el("span", "", `₹${item.line_total}`));
      cartBody.appendChild(row);
    }
    const summary = el("div", "cart-summary");
    summary.appendChild(el("span", "", "Total"));
    summary.appendChild(el("span", "", `₹${cart.total}`));
    cartBody.appendChild(summary);

    if (cart.eta_minutes !== null && cart.eta_minutes !== undefined) {
      cartBody.appendChild(el("div", "cart-eta", `ETA: ${cart.eta_minutes} min`));
    }
    for (const w of cart.warnings || []) {
      cartBody.appendChild(el("div", "alert warn", w));
    }
  }

  function renderOrders(orders) {
    ordersBody.textContent = "";
    if (!orders || orders.length === 0) {
      ordersBody.classList.add("muted");
      ordersBody.textContent = "No orders yet.";
      stopPolling();
      return;
    }
    ordersBody.classList.remove("muted");
    let hasActive = false;

    for (const o of orders) {
      if (!TERMINAL_STATUSES.has(o.status)) hasActive = true;
      const card = el("div", "order-card");

      const head = el("div", "order-head");
      head.appendChild(el("span", "", o.order_id));
      const badgeClass =
        o.status === "DELIVERED"
          ? "badge delivered"
          : o.status === "CANCELLED"
          ? "badge cancelled"
          : "badge";
      head.appendChild(el("span", badgeClass, o.status));
      card.appendChild(head);

      const restName = o.restaurant ? o.restaurant.name : "";
      card.appendChild(el("div", "muted", `${restName} · ₹${o.total}`));
      if (!TERMINAL_STATUSES.has(o.status)) {
        card.appendChild(
          el("div", "muted", `~${o.minutes_remaining} min remaining`)
        );
      }
      if (o.cancellable) {
        const cancelBtn = el("button", "btn danger-outline", "Cancel order");
        cancelBtn.type = "button";
        cancelBtn.style.marginTop = "6px";
        cancelBtn.addEventListener("click", async () => {
          cancelBtn.disabled = true;
          await apiFetch(`/api/orders/${encodeURIComponent(o.order_id)}/cancel`, {
            method: "POST",
          });
          await refreshOrders();
        });
        card.appendChild(cancelBtn);
      }
      ordersBody.appendChild(card);
    }

    if (hasActive && !orderPollTimer) {
      orderPollTimer = setInterval(refreshOrders, 5000);
    } else if (!hasActive) {
      stopPolling();
    }
  }

  async function refreshCart() {
    const res = await apiFetch("/api/cart");
    if (res.ok) renderCart(await res.json());
  }

  async function refreshOrders() {
    const res = await apiFetch("/api/orders?limit=10");
    if (res.ok) renderOrders(await res.json());
  }

  chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (sending) return;
    const message = chatInput.value.trim();
    if (!message) return;

    chatInput.value = "";
    sending = true;
    btnSend.disabled = true;
    addMessage("user", message);

    let assistantBubble = null;
    let assistantText = "";
    const toolCards = new Map();
    let placedOrder = false;

    try {
      const payload = { message };
      if (sessionId) payload.session_id = sessionId;
      const res = await apiFetch("/api/genie/chat", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      if (!res.ok || !res.body) {
        addMessage("error", `Request failed (${res.status}).`);
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          let eventName = "message";
          const dataLines = [];
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trim());
            }
          }
          if (dataLines.length === 0) continue;
          const data = JSON.parse(dataLines.join("\n"));

          if (eventName === "session" && data.session_id) {
            sessionId = data.session_id;
            sessionStorage.setItem(SESSION_KEY, sessionId);
          } else if (eventName === "text") {
            if (!assistantBubble) assistantBubble = addMessage("assistant", "");
            assistantText += data.delta || "";
            assistantBubble.textContent = assistantText;
            scrollToBottom();
          } else if (eventName === "tool_call") {
            const card = createToolCard(data.id, data.name, data.arguments || {});
            toolCards.set(data.id, card);
          } else if (eventName === "tool_result") {
            const card = toolCards.get(data.id);
            if (card) updateToolCard(card, data);
            if (data.name === "place_order" && data.ok) placedOrder = true;
          } else if (eventName === "cart") {
            renderCart(data);
          } else if (eventName === "error") {
            addMessage("error", data.message || "Agent error.");
          }
        }
      }

      if (placedOrder) {
        await refreshOrders();
      }
    } catch (err) {
      addMessage("error", String(err));
    } finally {
      sending = false;
      btnSend.disabled = false;
      chatInput.focus();
    }
  });

  // Boot
  if (token) {
    showApp();
  } else {
    showAuth();
  }
})();
