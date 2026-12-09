const list = document.getElementById("todos");
const status = document.getElementById("status");

export async function load() {
  try {
    const r = await fetch("/api/todos");
    if (!r.ok) throw new Error(r.status);
    const todos = await r.json();
    list.replaceChildren(...todos.map((t) => {
      const li = document.createElement("li");
      li.textContent = t.title;
      if (t.done) li.className = "done";
      return li;
    }));
    status.textContent = todos.length ? "" : "No todos yet.";
  } catch {
    status.textContent = "Could not load your todos. Try again in a moment.";
  }
}

load();
