lucide.createIcons();

// Replace with your Render backend URL (no trailing slash)
const API_BASE_URL = "https://wander-ai-tkjf.onrender.com";
const TRIPS_STORAGE_KEY = "wander_ai_trips_v1";
const PLACES_STORAGE_KEY = "wander_ai_saved_places_v1";

let map = null;
let markersLayer = null;
let currentSession = null; // Stores itinerary, stops, and OpenRouter reasoning_details

function loadStorage(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key) || JSON.stringify(fallback));
  } catch {
    return fallback;
  }
}

function saveStorage(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {}
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderMarkdown(rawText) {
  const escaped = escapeHtml(rawText);
  const html = escaped
    .replace(/\*\*(.*?)\*\*/g, '<strong class="text-indigo-700 font-bold">$1</strong>')
    .replace(/^### (.*?)$/gm, '<h4 class="text-lg font-bold text-gray-800 mt-5 mb-2">$1</h4>')
    .replace(/^## (.*?)$/gm, '<h3 class="text-2xl font-extrabold text-indigo-600 mt-8 mb-4 border-b border-indigo-100 pb-2">$1</h3>')
    .replace(/^\* (.*?)$/gm, '<li class="ml-5 list-disc text-gray-600 mb-2">$1</li>')
    .replace(/\n/g, "<br/>");
  return `<div class="prose max-w-none">${html}</div>`;
}

function ensureMap() {
  const el = document.getElementById("map");
  if (!el || typeof L === "undefined") return null;
  if (!map) {
    map = L.map("map").setView([22.5726, 88.3639], 5);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);
    markersLayer = L.layerGroup().addTo(map);
  }
  return map;
}

function plotStops(stops = []) {
  const instance = ensureMap();
  if (!instance || !markersLayer) return;
  markersLayer.clearLayers();

  const valid = stops.filter(
    (s) => Number.isFinite(Number(s.lat)) && Number.isFinite(Number(s.lng))
  );
  if (!valid.length) return;

  const latLngs = valid.map((s) => [Number(s.lat), Number(s.lng)]);
  if (latLngs.length > 1) {
    L.polyline(latLngs, { color: "#4f46e5", weight: 3, dashArray: "6 6" }).addTo(markersLayer);
  }

  valid.forEach((s, idx) => {
    L.marker([Number(s.lat), Number(s.lng)])
      .bindPopup(`<strong>${idx + 1}. ${escapeHtml(s.name)}</strong>`)
      .addTo(markersLayer);
  });

  instance.fitBounds(L.latLngBounds(latLngs), { padding: [36, 36], maxZoom: 12 });
}

function renderSession(session) {
  currentSession = session;
  document.getElementById("ui-origin").textContent = session.origin || "--";
  document.getElementById("ui-dest").textContent = session.destination || "--";
  document.getElementById("itinerary-content").innerHTML = renderMarkdown(session.itinerary || "");
  document.getElementById("main-content").classList.remove("hidden");
  plotStops(session.stops || []);
}

function openDrawer(title, items) {
  const panel = document.getElementById("drawerPanel");
  const titleEl = document.getElementById("drawerTitle");
  const bodyEl = document.getElementById("drawerBody");
  titleEl.textContent = title;
  bodyEl.innerHTML = "";

  if (!items.length) {
    bodyEl.innerHTML = `<span class="text-gray-500">Nothing saved yet.</span>`;
  } else {
    items.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "px-3 py-1.5 rounded-lg bg-indigo-50 text-indigo-700 font-medium hover:bg-indigo-100";
      btn.textContent = item.label;
      btn.onclick = () => {
        item.onSelect();
        panel.classList.add("hidden");
      };
      bodyEl.appendChild(btn);
    });
  }
  panel.classList.remove("hidden");
}

document.getElementById("closeDrawerBtn").onclick = () => {
  document.getElementById("drawerPanel").classList.add("hidden");
};

document.getElementById("navTripsBtn").onclick = () => {
  const trips = loadStorage(TRIPS_STORAGE_KEY, []);
  openDrawer(
    "My Trips",
    trips.map((t) => ({
      label: `${t.origin} -> ${t.destination} (${t.days}d)`,
      onSelect: () => renderSession(t),
    }))
  );
};

document.getElementById("navSavedBtn").onclick = () => {
  const places = loadStorage(PLACES_STORAGE_KEY, []);
  openDrawer(
    "Saved Places",
    places.map((p) => ({
      label: `${p.name} (${p.lat}, ${p.lng})`,
      onSelect: () => plotStops([p]),
    }))
  );
};

document.getElementById("exportBtn").onclick = () => {
  if (!currentSession) return;
  const blob = new Blob([JSON.stringify(currentSession, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "wander-ai-itinerary.json";
  a.click();
  URL.revokeObjectURL(url);
};

document.getElementById("searchForm").addEventListener("submit", async (e) => {
  e.preventDefault();

  const payload = {
    origin: document.getElementById("origin").value.trim(),
    destination: document.getElementById("destination").value.trim(),
    days: Number(document.getElementById("days").value) || 3,
    pax: Number(document.getElementById("pax").value) || 1,
    budget: Number(document.getElementById("budget").value) || 0,
    mode: document.getElementById("transport").value,
    pace: document.getElementById("pace").value,
    comments: document.getElementById("comments").value.trim(),
  };

  const btn = document.getElementById("generateBtn");
  const btnText = document.getElementById("btnText");
  btn.disabled = true;
  btn.classList.add("opacity-75", "cursor-not-allowed");
  btnText.innerHTML = '<i data-lucide="loader-2" class="w-5 h-5 animate-spin"></i>';
  lucide.createIcons();

  try {
    const res = await fetch(`${API_BASE_URL}/api/plan-itinerary`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      throw new Error(`OpenRouter Backend Error (${res.status}): ${await res.text()}`);
    }

    const data = await res.json();
    const session = {
      ...payload,
      itinerary: data.itinerary || "",
      stops: data.stops || [],
      messages: data.messages || [],
    };

    const trips = loadStorage(TRIPS_STORAGE_KEY, []);
    trips.unshift({ ...session, savedAt: new Date().toISOString() });
    saveStorage(TRIPS_STORAGE_KEY, trips.slice(0, 15));

    const places = loadStorage(PLACES_STORAGE_KEY, []);
    (data.stops || []).forEach((s) => {
      if (!places.some((p) => p.name === s.name)) places.unshift(s);
    });
    saveStorage(PLACES_STORAGE_KEY, places.slice(0, 30));

    renderSession(session);
    setTimeout(() => {
      document.getElementById("main-content").scrollIntoView({ behavior: "smooth", block: "start" });
    }, 100);
  } catch (error) {
    alert(error.message);
  } finally {
    btn.disabled = false;
    btn.classList.remove("opacity-75", "cursor-not-allowed");
    btnText.textContent = "Route It";
  }
});

document.getElementById("refineForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!currentSession) return;
  const input = document.getElementById("refineInput");
  const instruction = input.value.trim();
  if (!instruction) return;

  const btn = document.getElementById("refineBtn");
  btn.disabled = true;
  btn.textContent = "Thinking...";

  try {
    const res = await fetch(`${API_BASE_URL}/api/refine-itinerary`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        instruction,
        messages: currentSession.messages || [],
      }),
    });
    if (!res.ok) {
      throw new Error(`OpenRouter Refine Error (${res.status}): ${await res.text()}`);
    }

    const data = await res.json();
    currentSession = {
      ...currentSession,
      itinerary: data.itinerary || currentSession.itinerary,
      messages: data.messages || currentSession.messages,
    };
    input.value = "";
    renderSession(currentSession);
  } catch (error) {
    alert(error.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Refine";
  }
});
