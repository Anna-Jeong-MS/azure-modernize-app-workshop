async function loadHourly() {
  const chart = document.getElementById("hourly-chart");
  try {
    const res = await fetch("/api/stats/hourly");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const rows = await res.json();
    const max = Math.max(1, ...rows.map((r) => r.impressions));
    chart.replaceChildren(
      ...rows.map((r) => {
        const bar = document.createElement("div");
        bar.className = "bar";
        const fill = document.createElement("div");
        fill.className = "fill";
        fill.style.height = `${(r.impressions / max) * 100}%`;
        fill.title = `${r.hour}시 : ${r.impressions.toLocaleString()}건`;
        const label = document.createElement("span");
        label.textContent = r.hour;
        bar.append(fill, label);
        return bar;
      })
    );
  } catch (err) {
    chart.textContent = "차트를 불러오지 못했습니다.";
  }
}

loadHourly();
setInterval(loadHourly, 30000);
