(() => {
  const timeDisplay = document.querySelector("[data-time-format]");
  if (timeDisplay) {
    const updateClock = () => {
      const use24Hour = timeDisplay.dataset.timeFormat === "24h";
      timeDisplay.textContent = new Intl.DateTimeFormat(undefined, {
        hour: "2-digit",
        minute: "2-digit",
        hour12: !use24Hour,
      }).format(new Date());
    };
    updateClock();
    window.setInterval(updateClock, 30000);
  }

  const themeBody = document.body;
  const themePreference = themeBody?.dataset.themePreference || "system";
  const themeMedia = window.matchMedia("(prefers-color-scheme: dark)");
  const applyTheme = () => {
    const resolvedTheme = themePreference === "system"
      ? (themeMedia.matches ? "dark" : "light")
      : themePreference;
    themeBody?.setAttribute("data-theme", resolvedTheme);
    const themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) themeColor.setAttribute("content", resolvedTheme === "dark" ? "#111827" : "#0f172a");
    document.documentElement.style.colorScheme = resolvedTheme;
  };
  applyTheme();
  if (themePreference === "system") themeMedia.addEventListener?.("change", applyTheme);
  let deferredInstallPrompt = null;
  const passwordToggle = document.querySelector("[data-password-toggle]");
  const passwordInput = document.getElementById("id_password");
  if (passwordToggle && passwordInput) {
    passwordToggle.addEventListener("click", () => {
      const showing = passwordInput.type === "password";
      passwordInput.type = showing ? "text" : "password";
      passwordToggle.setAttribute("aria-pressed", String(showing));
      passwordToggle.setAttribute("aria-label", showing ? "Hide password" : "Show password");
      passwordToggle.textContent = showing ? "⊘" : "◉";
    });
  }

  const installButton = document.querySelector("[data-install-app]");
  const installHelp = document.querySelector("[data-install-app-help]");
  const installMessage = document.querySelector("[data-install-app-message]");
  const installInstructions = document.querySelector("[data-install-app-instructions]");
  const installConfirm = document.querySelector("[data-install-app-confirm]");
  const installClose = document.querySelector("[data-install-app-close]");
  const standaloneQuery = window.matchMedia("(display-mode: standalone)");
  const isInstalled = () => standaloneQuery.matches || window.navigator.standalone === true;
  const closeInstallHelp = () => {
    if (installHelp) installHelp.hidden = true;
    if (installButton) installButton.setAttribute("aria-expanded", "false");
  };
  const showInstallConfirmation = () => {
    if (!installHelp || !installButton) return;
    if (installMessage) installMessage.hidden = false;
    if (installInstructions) installInstructions.hidden = true;
    if (installConfirm) installConfirm.hidden = false;
    installHelp.hidden = false;
    installButton.setAttribute("aria-expanded", "true");
  };
  const showManualInstallHelp = () => {
    if (!installHelp || !installButton) return;
    const userAgent = window.navigator.userAgent || "";
    let instructions = "This browser does not provide a direct install prompt. Open its menu and choose “Install app” or “Add to Home screen”.";
    if (/iPad|iPhone|iPod/.test(userAgent) && !window.MSStream) {
      instructions = "On iPhone or iPad, tap Share in Safari, then choose “Add to Home Screen”.";
    } else if (/Android/i.test(userAgent)) {
      instructions = "Open the browser menu and choose “Install app” or “Add to Home screen”.";
    }
    if (installMessage) installMessage.hidden = true;
    if (installInstructions) {
      installInstructions.textContent = instructions;
      installInstructions.hidden = false;
    }
    if (installConfirm) installConfirm.hidden = true;
    installHelp.hidden = false;
    installButton.setAttribute("aria-expanded", "true");
  };
  const syncInstallAvailability = () => {
    if (!installButton) return;
    installButton.hidden = isInstalled();
    if (isInstalled()) closeInstallHelp();
  };
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredInstallPrompt = event;
  });
  if (installButton) {
    installButton.addEventListener("click", () => {
      if (isInstalled()) return;
      if (installHelp && !installHelp.hidden) closeInstallHelp();
      else showInstallConfirmation();
    });
    if (installConfirm) {
      installConfirm.addEventListener("click", async () => {
        if (isInstalled()) return;
        const promptEvent = deferredInstallPrompt;
        if (!promptEvent) {
          showManualInstallHelp();
          return;
        }
        deferredInstallPrompt = null;
        try {
          await promptEvent.prompt();
          const choice = await promptEvent.userChoice;
          if (choice?.outcome === "accepted") closeInstallHelp();
          else showInstallConfirmation();
        } catch (_) {
          showManualInstallHelp();
        }
      });
    }
    if (installClose) installClose.addEventListener("click", closeInstallHelp);
    document.addEventListener("click", (event) => {
      if (installHelp && !installHelp.hidden && !installHelp.contains(event.target) && !installButton.contains(event.target)) closeInstallHelp();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeInstallHelp();
    });
    syncInstallAvailability();
    standaloneQuery.addEventListener?.("change", syncInstallAvailability);
  }
  window.addEventListener("appinstalled", () => {
    deferredInstallPrompt = null;
    syncInstallAvailability();
  });

  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/service-worker.js", { scope: "/" }).catch((error) => {
        console.error("StrideLease offline support could not be registered:", error);
      });
    });
  }

  const unitStatusToggle = document.querySelector("[data-unit-status-toggle]");
  if (unitStatusToggle) {
    const statusInput = document.getElementById("id_status");
    const statusButtons = unitStatusToggle.querySelectorAll("[data-unit-status]");
    const syncUnitStatus = () => statusButtons.forEach((button) => {
      const selected = statusInput && statusInput.value === button.dataset.unitStatus;
      button.classList.toggle("selected", Boolean(selected));
      button.setAttribute("aria-pressed", String(Boolean(selected)));
    });
    statusButtons.forEach((button) => button.addEventListener("click", () => {
      if (statusInput) statusInput.value = button.dataset.unitStatus;
      syncUnitStatus();
    }));
    syncUnitStatus();
  }
  const unitBackdrop = document.querySelector("[data-unit-backdrop]");
  const openUnit = document.querySelector("[data-open-unit]");
  const closeUnit = document.querySelector("[data-close-unit]");
  const setUnitSheet = (open) => {
    if (!unitBackdrop) return;
    unitBackdrop.hidden = !open;
    document.body.classList.toggle("sheet-open", open);
  };
  if (openUnit) openUnit.addEventListener("click", () => setUnitSheet(true));
  if (closeUnit) closeUnit.addEventListener("click", () => setUnitSheet(false));
  if (unitBackdrop) unitBackdrop.addEventListener("click", (event) => {
    if (event.target === unitBackdrop) setUnitSheet(false);
  });
  if (unitBackdrop && unitBackdrop.querySelector(".field-error")) setUnitSheet(true);

  const maintenanceBackdrop = document.querySelector("[data-maintenance-backdrop]");
  const openMaintenance = document.querySelector("[data-open-maintenance]");
  const closeMaintenance = document.querySelector("[data-close-maintenance]");
  const setMaintenanceSheet = (open) => {
    if (!maintenanceBackdrop) return;
    maintenanceBackdrop.hidden = !open;
    document.body.classList.toggle("sheet-open", open);
  };
  if (openMaintenance) openMaintenance.addEventListener("click", () => setMaintenanceSheet(true));
  if (closeMaintenance) closeMaintenance.addEventListener("click", () => setMaintenanceSheet(false));
  if (maintenanceBackdrop) maintenanceBackdrop.addEventListener("click", (event) => {
    if (event.target === maintenanceBackdrop) setMaintenanceSheet(false);
  });
  if (maintenanceBackdrop && maintenanceBackdrop.querySelector(".field-error")) setMaintenanceSheet(true);

  const expenseBackdrop = document.querySelector("[data-expense-backdrop]");
  const openExpense = document.querySelector("[data-open-expense]");
  const closeExpense = document.querySelector("[data-close-expense]");
  const setExpenseSheet = (open) => {
    if (!expenseBackdrop) return;
    expenseBackdrop.hidden = !open;
    document.body.classList.toggle("sheet-open", open);
  };
  if (openExpense) openExpense.addEventListener("click", () => setExpenseSheet(true));
  if (closeExpense) closeExpense.addEventListener("click", () => setExpenseSheet(false));
  if (expenseBackdrop) expenseBackdrop.addEventListener("click", (event) => {
    if (event.target === expenseBackdrop) setExpenseSheet(false);
  });
  if (expenseBackdrop && expenseBackdrop.querySelector(".field-error")) setExpenseSheet(true);

  const paymentBackdrop = document.querySelector("[data-payment-backdrop]");
  const openPayment = document.querySelector("[data-open-payment]");
  const closePayment = document.querySelector("[data-close-payment]");
  const setPaymentSheet = (open) => {
    if (!paymentBackdrop) return;
    paymentBackdrop.hidden = !open;
    document.body.classList.toggle("sheet-open", open);
  };
  if (openPayment) openPayment.addEventListener("click", () => setPaymentSheet(true));
  if (closePayment) closePayment.addEventListener("click", () => setPaymentSheet(false));
  if (paymentBackdrop) paymentBackdrop.addEventListener("click", (event) => {
    if (event.target === paymentBackdrop) setPaymentSheet(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setPaymentSheet(false);
  });

  const toggle = document.querySelector("[data-menu-toggle]");
  const sidebar = document.getElementById("sidebar");
  if (toggle && sidebar) {
    toggle.addEventListener("click", () => sidebar.classList.toggle("sidebar-open"));
  }
  document.querySelectorAll("[data-menu-close]").forEach((button) => {
    button.addEventListener("click", () => sidebar && sidebar.classList.remove("sidebar-open"));
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && sidebar) sidebar.classList.remove("sidebar-open");
  });

  const notificationButton = document.querySelector(".notification-button");
  const notificationPanel = document.getElementById("notification-panel");
  const notificationList = document.querySelector("[data-notification-list]");
  const notificationClose = document.querySelector("[data-notifications-close]");
  if (notificationButton && notificationPanel && notificationList) {
    const closeNotifications = () => {
      notificationPanel.hidden = true;
      notificationButton.setAttribute("aria-expanded", "false");
    };

    const showNotificationState = (message) => {
      notificationList.replaceChildren();
      const state = document.createElement("p");
      state.className = "notification-state";
      state.textContent = message;
      notificationList.append(state);
    };

    const updateNotificationBadge = (count) => {
      const indicator = notificationButton.querySelector("[data-notification-count]");
      if (!indicator) return;
      indicator.textContent = count > 9 ? "9+" : String(count);
      indicator.hidden = count === 0;
    };
    // Show the unread count on the bell as soon as the page loads.
    fetch(notificationButton.dataset.notificationsUrl, { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => { if (data) updateNotificationBadge(data.alert_count); })
      .catch(() => {});

    const loadNotifications = async () => {
      showNotificationState("Loading notifications…");
      try {
        const response = await fetch(notificationButton.dataset.notificationsUrl, {
          headers: { Accept: "application/json" },
          credentials: "same-origin",
        });
        if (!response.ok) throw new Error(`Notification request failed (${response.status}).`);
        const data = await response.json();
        updateNotificationBadge(data.alert_count);
        if (!data.notifications.length) {
          showNotificationState("You’re all caught up.");
          return;
        }

        notificationList.replaceChildren();
        data.notifications.forEach((item) => {
          const link = document.createElement("a");
          link.className = `notification-item notification-${item.type}`;
          link.href = item.url;
          link.dataset.notificationId = item.id;
          link.addEventListener("click", async (event) => {
            if (item.is_read) return;
            event.preventDefault();
            try {
              await sendNotificationAction(notificationButton.dataset.markReadUrl, { notification_id: item.id });
            } catch (error) { console.error(error); }
            window.location.assign(link.href);
          });
          const title = document.createElement("strong");
          title.textContent = item.title;
          const message = document.createElement("span");
          message.textContent = item.message;
          link.append(title, message);
          notificationList.append(link);
        });
      } catch (error) {
        showNotificationState("Couldn’t load notifications. Please try again.");
        console.error(error);
      }
    };

    notificationButton.addEventListener("click", () => {
      const opening = notificationPanel.hidden;
      notificationPanel.hidden = !opening;
      notificationButton.setAttribute("aria-expanded", String(opening));
      if (opening) loadNotifications();
    });
    if (notificationClose) notificationClose.addEventListener("click", closeNotifications);
    document.addEventListener("click", (event) => {
      if (!notificationPanel.hidden && !notificationPanel.contains(event.target) && !notificationButton.contains(event.target)) {
        closeNotifications();
      }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeNotifications();
    });
  }

  const notificationCards = document.querySelectorAll("[data-alert-id]");
  const unreadCount = document.querySelector("[data-unread-count]");
  const markAllRead = document.querySelector("[data-mark-all-read]");
  const csrfToken = document.cookie.split("; ").find((item) => item.startsWith("csrftoken="))?.split("=")[1] || "";
  const updateUnreadCount = () => {
    const count = document.querySelectorAll("[data-alert-id]:not(.is-read)").length;
    if (unreadCount) unreadCount.textContent = String(count);
  };
  const sendNotificationAction = async (url, body) => {
    const response = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "X-CSRFToken": decodeURIComponent(csrfToken), "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", Accept: "application/json" },
      body: body ? new URLSearchParams(body).toString() : "",
    });
    if (!response.ok) throw new Error("Notification update failed (" + response.status + ").");
    return response.json();
  };
  notificationCards.forEach((card) => {
    if (card.querySelector(".notification-unread-dot")?.hidden) card.classList.add("is-read");
    card.addEventListener("click", async (event) => {
      if (card.classList.contains("is-read")) return;
      event.preventDefault();
      try {
        await sendNotificationAction(card.dataset.readUrl, { notification_id: card.dataset.alertId });
        card.classList.add("is-read");
        const dot = card.querySelector(".notification-unread-dot");
        if (dot) dot.hidden = true;
        updateUnreadCount();
      } catch (error) { console.error(error); }
      window.location.assign(card.href);
    });
  });
  if (markAllRead) markAllRead.addEventListener("click", async () => {
    markAllRead.disabled = true;
    try {
      await sendNotificationAction(markAllRead.dataset.readAllUrl, null);
      notificationCards.forEach((card) => {
        card.classList.add("is-read");
        const dot = card.querySelector(".notification-unread-dot");
        if (dot) dot.hidden = true;
      });
      updateUnreadCount();
    } catch (error) { console.error(error); }
    finally { markAllRead.disabled = false; }
  });
  updateUnreadCount();
  // Gmail-style account switcher. Only account identity and historical role are
  // stored on this browser; passwords and authentication tokens are never saved.
  const accountSwitcher = document.querySelector("[data-account-switcher]");
  if (accountSwitcher) {
    const toggle = accountSwitcher.querySelector("[data-account-switcher-toggle]");
    const menu = accountSwitcher.querySelector("[data-account-switcher-menu]");
    const historyList = accountSwitcher.querySelector("[data-account-switcher-history]");
    const historyKey = "stridelease.accountHistory.v1";
    const current = {
      email: accountSwitcher.dataset.accountEmail || "",
      username: accountSwitcher.dataset.accountUsername || "",
      name: accountSwitcher.dataset.accountName || "",
      role: accountSwitcher.dataset.accountRole || "manager",
      roleLabel: accountSwitcher.dataset.accountRoleLabel || "Property Manager",
      lastUsed: new Date().toISOString()
    };
    const readHistory = () => {
      try {
        const parsed = JSON.parse(window.localStorage.getItem(historyKey) || "[]");
        return Array.isArray(parsed) ? parsed.filter((item) => item && typeof item === "object") : [];
      } catch (_) { return []; }
    };
    const identityKey = (item) => `${String(item.email || item.username || "").toLowerCase()}::${item.role || "manager"}`;
    const history = readHistory();
    const key = identityKey(current);
    const previous = history.filter((item) => identityKey(item) !== key);
    const nextHistory = [current, ...history.filter((item) => identityKey(item) !== key)].slice(0, 8);
    try { window.localStorage.setItem(historyKey, JSON.stringify(nextHistory)); } catch (_) {}

    if (historyList) {
      historyList.replaceChildren();
      if (!previous.length) {
        const empty = document.createElement("p");
        empty.className = "account-switcher-empty";
        empty.textContent = "No other accounts on this device yet.";
        historyList.append(empty);
      } else {
        previous.slice(0, 7).forEach((item) => {
          const link = document.createElement("a");
          link.className = "account-switcher-history-item";
          const email = item.email || item.username || "";
          const role = ["admin", "tenant", "manager"].includes(item.role) ? item.role : "manager";
          link.href = `/accounts/login/?account_email=${encodeURIComponent(email)}&role=${encodeURIComponent(role)}&add_account=1`;
          const avatar = document.createElement("span");
          avatar.className = "account-switcher-avatar";
          avatar.textContent = String(item.name || email || "?").trim().charAt(0).toUpperCase();
          const details = document.createElement("span");
          details.className = "account-switcher-history-copy";
          const name = document.createElement("strong");
          name.textContent = item.name || item.username || email;
          const address = document.createElement("span");
          address.textContent = email;
          const roleLabel = document.createElement("small");
          roleLabel.textContent = item.roleLabel || (role === "admin" ? "Administrator" : role === "tenant" ? "Tenant" : "Property Manager");
          details.append(name, address, roleLabel);
          link.append(avatar, details);
          historyList.append(link);
        });
      }
    }
    const closeMenu = () => {
      if (!menu || !toggle) return;
      menu.hidden = true;
      toggle.setAttribute("aria-expanded", "false");
    };
    if (toggle && menu) {
      toggle.addEventListener("click", (event) => {
        event.stopPropagation();
        const opening = menu.hidden;
        menu.hidden = !opening;
        toggle.setAttribute("aria-expanded", String(opening));
      });
      document.addEventListener("click", (event) => {
        if (!accountSwitcher.contains(event.target)) closeMenu();
      });
      document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closeMenu();
      });
    }
  }

  const chart = document.getElementById("cash-chart");
  const labelsTarget = document.getElementById("chart-labels");
  const labelsNode = document.getElementById("chart-label-data");
  const datesNode = document.getElementById("chart-date-label-data");
  const valuesNode = document.getElementById("chart-value-data");
  const chartWrap = document.querySelector("[data-cash-chart-wrap]");
  const tooltip = document.getElementById("cash-chart-tooltip");
  if (!chart || !labelsTarget || !labelsNode || !valuesNode || !datesNode || !chartWrap || !tooltip) return;

  const labels = JSON.parse(labelsNode.textContent);
  const dates = JSON.parse(datesNode.textContent);
  const values = JSON.parse(valuesNode.textContent);
  const width = 700, height = 190, left = 8, right = 692, top = 14, bottom = 164;
  const max = Math.max(...values.filter((value) => value !== null), 1) * 1.18;
  const points = values.map((value, index) => {
    const x = left + (labels.length < 2 ? 0 : (right - left) * index / (labels.length - 1));
    const y = value === null ? bottom : bottom - (value / max) * (bottom - top);
    return [x, y];
  });
  const line = points.filter((point, index) => values[index] !== null).map((point) => point.join(",")).join(" ");
  const area = left + "," + bottom + " " + line + " " + right + "," + bottom;
  chart.innerHTML =
    '<defs><linearGradient id="cash-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="#3b82f6" stop-opacity=".20"/><stop offset="100%" stop-color="#3b82f6" stop-opacity="0"/></linearGradient></defs>' +
    [0,1,2].map((row) => '<line x1="' + left + '" y1="' + (top + row * (bottom-top)/2) + '" x2="' + right + '" y2="' + (top + row * (bottom-top)/2) + '" stroke="var(--chart-grid, #edf1f7)" stroke-dasharray="4 5"/>').join("") +
    '<polygon points="' + area + '" fill="url(#cash-fill)"/>' +
    '<polyline points="' + line + '" fill="none" stroke="#3b82f6" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>' +
    '<line data-chart-guide x1="' + (points[0]?.[0] || left) + '" y1="' + top + '" x2="' + (points[0]?.[0] || left) + '" y2="' + bottom + '" stroke="#3b82f6" stroke-opacity=".55" stroke-dasharray="3 4" visibility="hidden"/>' +
    points.map(([x,y],index) => values[index] === null ? "" : '<circle data-chart-point="' + index + '" cx="' + x + '" cy="' + y + '" r="4.5" fill="#fff" stroke="#3b82f6" stroke-width="2.5"/>').join("") +
    '<rect data-chart-hit-area x="' + left + '" y="' + top + '" width="' + (right-left) + '" height="' + (bottom-top) + '" fill="transparent" style="cursor:crosshair;touch-action:pan-y"/>';
  labelsTarget.innerHTML = labels.map((label) => '<span>' + label + '</span>').join("");

  const currency = document.body.dataset.currency || "PHP";
  const formatter = new Intl.NumberFormat(undefined, {style:"currency",currency:currency,maximumFractionDigits:2});
  const dateNode = tooltip.querySelector("[data-chart-tooltip-date]");
  const amountNode = tooltip.querySelector("[data-chart-tooltip-amount]");
  const guide = chart.querySelector("[data-chart-guide]");
  const hitArea = chart.querySelector("[data-chart-hit-area]");
  let selectedIndex = 0;
  const selectPoint = (index) => {
    if (!points.length) return;
    selectedIndex = Math.max(0, Math.min(points.length - 1, index));
    const point = points[selectedIndex], x = point[0], y = point[1];
    chart.querySelectorAll("[data-chart-point]").forEach((node, nodeIndex) => {
      node.setAttribute("r", nodeIndex === selectedIndex ? "7" : "4.5");
      node.setAttribute("fill", nodeIndex === selectedIndex ? "#3b82f6" : "#fff");
      node.setAttribute("stroke", nodeIndex === selectedIndex ? "#fff" : "#3b82f6");
    });
    guide.setAttribute("x1", x); guide.setAttribute("x2", x); guide.setAttribute("visibility", "visible");
    dateNode.textContent = dates[selectedIndex] || labels[selectedIndex];
    amountNode.textContent = values[selectedIndex] === null ? "—" : formatter.format(Number(values[selectedIndex]));
    tooltip.hidden = false;
    const rect = chartWrap.getBoundingClientRect();
    const tipWidth = Math.min(180, rect.width - 16);
    const tipLeft = Math.max(8, Math.min(rect.width - tipWidth - 8, (x / width) * rect.width - tipWidth / 2));
    tooltip.style.left = tipLeft + "px";
    tooltip.style.top = Math.max(2, (y / height) * rect.height - 62) + "px";
  };
  const nearestIndex = (clientX) => {
    const rect = chart.getBoundingClientRect();
    const svgX = ((clientX - rect.left) / rect.width) * width;
    return points.reduce((best,indexPoint,index) =>
      Math.abs(indexPoint[0] - svgX) < Math.abs(points[best][0] - svgX) ? index : best, 0);
  };
  hitArea.addEventListener("pointerdown", (event) => {
    hitArea.setPointerCapture?.(event.pointerId);
    selectPoint(nearestIndex(event.clientX));
  });
  hitArea.addEventListener("pointermove", (event) => {
    if (event.pointerType === "mouse" || event.buttons || event.pressure > 0) selectPoint(nearestIndex(event.clientX));
  });
  hitArea.addEventListener("pointerup", (event) => selectPoint(nearestIndex(event.clientX)));
  chart.addEventListener("keydown", (event) => {
    if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      event.preventDefault(); selectPoint(selectedIndex + (event.key === "ArrowRight" ? 1 : -1));
    } else if (event.key === "Home") { event.preventDefault(); selectPoint(0); }
    else if (event.key === "End") { event.preventDefault(); selectPoint(points.length - 1); }
  });
  selectPoint(0);


})();

// Maintenance sheet: show the chosen photo's file name on the "Add photo" button.
document.querySelectorAll("input[type=file][name=photo]").forEach((input) => {
  const label = input.closest(".field-group")?.querySelector("[data-photo-label]");
  if (!label) return;
  input.addEventListener("change", () => {
    label.textContent = input.files && input.files[0] ? input.files[0].name : "Add photo";
  });
});
