const kaspiRefresh = document.getElementById("kaspiRefresh");

kaspiRefresh?.addEventListener("click", async () => {
  const status = document.getElementById("kaspiRefreshStatus");
  const city = kaspiRefresh.form.elements.city.value;
  const endpoint = "/api/kaspi-refresh";
  kaspiRefresh.disabled = true;
  status.textContent = "Проверяем получение сегодня и завтра…";

  try {
    const read = async (options) => {
      const response = await fetch(endpoint, options);
      const report = await response.json();
      if (!response.ok || report.error) throw new Error(report.error || "Ошибка обновления Kaspi.");
      return report;
    };
    let report = await read({
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({city}),
    });
    if (report.city !== city) {
      status.textContent = "Сначала завершится проверка другого города.";
      return;
    }
    while (report.running) {
      await new Promise((resolve) => setTimeout(resolve, 2500));
      report = await read();
      if (report.city !== city) {
        status.textContent = "Проверка переключилась на другой город. Покажите таблицу заново.";
        return;
      }
    }
    if (!report.refreshed) {
      status.textContent = "Kaspi пока не вернул свежих предложений.";
      return;
    }
    const url = new URL(location.href);
    url.searchParams.set("city", city);
    url.searchParams.set("q", kaspiRefresh.form.elements.q.value);
    location.assign(url);
  } catch (error) {
    status.textContent = error.message;
  } finally {
    kaspiRefresh.disabled = false;
  }
});
