(() => {
  "use strict";

  const STORAGE_KEY = "antigravity_todos_v1";

  const EMPTY_MESSAGES = {
    all: {
      title: "아직 등록된 할 일이 없어요",
      subtitle: "위 입력창에 오늘 해야 할 일을 추가해 보세요."
    },
    active: {
      title: "진행 중인 할 일이 없어요",
      subtitle: "모든 할 일을 완료했거나 새 작업을 기다리고 있어요."
    },
    completed: {
      title: "완료된 할 일이 아직 없어요",
      subtitle: "할 일을 마치면 체크박스를 눌러 완료로 표시해 보세요."
    }
  };

  /** @type {{ id: string, text: string, completed: boolean, createdAt: number }[]} */
  let todos = loadTodos();
  /** @type {'all' | 'active' | 'completed'} */
  let currentFilter = "all";

  // DOM Elements
  const todayDateEl = document.getElementById("today-date");
  const progressSummaryEl = document.getElementById("progress-summary");
  const progressBarEl = document.getElementById("progress-bar");
  const todoForm = document.getElementById("todo-form");
  const todoInput = document.getElementById("todo-input");
  const filterButtons = document.querySelectorAll(".filter-btn");
  const countAllEl = document.getElementById("count-all");
  const countActiveEl = document.getElementById("count-active");
  const countCompletedEl = document.getElementById("count-completed");
  const todoListEl = document.getElementById("todo-list");
  const emptyStateEl = document.getElementById("empty-state");
  const emptyTitleEl = document.getElementById("empty-title");
  const emptySubtitleEl = document.getElementById("empty-subtitle");
  const remainingCountEl = document.getElementById("remaining-count");
  const clearCompletedBtn = document.getElementById("clear-completed-btn");

  /**
   * Load todos safely from localStorage.
   */
  function loadTodos() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) return [];
      return parsed.filter(
        (item) =>
          item &&
          typeof item.id === "string" &&
          typeof item.text === "string" &&
          typeof item.completed === "boolean"
      );
    } catch {
      return [];
    }
  }

  /**
   * Persist todos safely to localStorage.
   */
  function saveTodos() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(todos));
    } catch {
      // Ignore storage quota or private-mode errors gracefully
    }
  }

  /**
   * Generate a unique identifier for each todo item.
   */
  function createId() {
    return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  }

  /**
   * Render today's date in Korean locale.
   */
  function renderDate() {
    const now = new Date();
    const formatted = new Intl.DateTimeFormat("ko-KR", {
      year: "numeric",
      month: "long",
      day: "numeric",
      weekday: "long"
    }).format(now);
    todayDateEl.textContent = formatted;
  }

  function addTodo(rawText) {
    const text = rawText.trim();
    if (!text) return false;

    todos.unshift({
      id: createId(),
      text,
      completed: false,
      createdAt: Date.now()
    });

    saveTodos();
    render();
    return true;
  }

  function toggleTodo(id) {
    const target = todos.find((todo) => todo.id === id);
    if (!target) return;
    target.completed = !target.completed;
    saveTodos();
    render();
  }

  function deleteTodo(id) {
    const nextTodos = todos.filter((todo) => todo.id !== id);
    if (nextTodos.length === todos.length) return;
    todos = nextTodos;
    saveTodos();
    render();
  }

  function clearCompleted() {
    const hasCompleted = todos.some((todo) => todo.completed);
    if (!hasCompleted) return;
    todos = todos.filter((todo) => !todo.completed);
    saveTodos();
    render();
  }

  function setFilter(nextFilter) {
    if (!["all", "active", "completed"].includes(nextFilter)) return;
    currentFilter = nextFilter;
    render();
  }

  function getFilteredTodos() {
    if (currentFilter === "active") {
      return todos.filter((todo) => !todo.completed);
    }
    if (currentFilter === "completed") {
      return todos.filter((todo) => todo.completed);
    }
    return todos;
  }

  /**
   * Build a single todo <li> element safely without innerHTML for user text.
   */
  function createTodoElement(todo) {
    const li = document.createElement("li");
    li.className = todo.completed ? "todo-item completed" : "todo-item";
    li.dataset.id = todo.id;

    const label = document.createElement("label");
    label.className = "todo-checkbox-label";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "todo-checkbox";
    checkbox.checked = todo.completed;
    checkbox.setAttribute("aria-label", `${todo.text} 완료 체크`);

    const span = document.createElement("span");
    span.className = "todo-text";
    span.textContent = todo.text;

    label.append(checkbox, span);

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "btn-delete";
    deleteBtn.setAttribute("aria-label", `${todo.text} 삭제`);
    deleteBtn.innerHTML = `
      <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <polyline points="3 6 5 6 21 6"></polyline>
        <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path>
        <path d="M10 11v6"></path>
        <path d="M14 11v6"></path>
        <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"></path>
      </svg>
    `;

    li.append(label, deleteBtn);
    return li;
  }

  /**
   * Re-render counts, filter state, list items, and footer controls.
   */
  function render() {
    const totalCount = todos.length;
    const completedCount = todos.filter((t) => t.completed).length;
    const activeCount = totalCount - completedCount;

    // Header progress
    progressSummaryEl.textContent = `${completedCount} / ${totalCount} 완료`;
    const percent = totalCount === 0 ? 0 : Math.round((completedCount / totalCount) * 100);
    progressBarEl.style.width = `${percent}%`;

    // Filter counts & active tab state
    countAllEl.textContent = String(totalCount);
    countActiveEl.textContent = String(activeCount);
    countCompletedEl.textContent = String(completedCount);

    filterButtons.forEach((btn) => {
      const isSelected = btn.dataset.filter === currentFilter;
      btn.classList.toggle("active", isSelected);
      btn.setAttribute("aria-selected", String(isSelected));
    });

    // List rendering
    const filtered = getFilteredTodos();
    todoListEl.textContent = "";

    if (filtered.length === 0) {
      const msg = EMPTY_MESSAGES[currentFilter];
      emptyTitleEl.textContent = msg.title;
      emptySubtitleEl.textContent = msg.subtitle;
      emptyStateEl.hidden = false;
    } else {
      emptyStateEl.hidden = true;
      const fragment = document.createDocumentFragment();
      filtered.forEach((todo) => {
        fragment.appendChild(createTodoElement(todo));
      });
      todoListEl.appendChild(fragment);
    }

    // Footer controls
    remainingCountEl.textContent = `${activeCount}개 남음`;
    clearCompletedBtn.disabled = completedCount === 0;
  }

  // Event Listeners
  todoForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const added = addTodo(todoInput.value);
    if (added) {
      todoInput.value = "";
      todoInput.focus();
    }
  });

  filterButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      setFilter(btn.dataset.filter);
    });
  });

  todoListEl.addEventListener("change", (event) => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement) || !target.classList.contains("todo-checkbox")) {
      return;
    }
    const item = target.closest(".todo-item");
    if (item && item.dataset.id) {
      toggleTodo(item.dataset.id);
    }
  });

  todoListEl.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const deleteBtn = target.closest(".btn-delete");
    if (!deleteBtn) return;
    const item = deleteBtn.closest(".todo-item");
    if (item && item.dataset.id) {
      deleteTodo(item.dataset.id);
    }
  });

  clearCompletedBtn.addEventListener("click", () => {
    clearCompleted();
  });

  // Initialize
  renderDate();
  render();
})();
