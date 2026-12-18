let chartInstance = null;

const maPeriodMap = { "1m": 7, "3m": 14, "6m": 20, "1y": 50, "2y": 100 };

function selectedSymbol() {
    const params = new URLSearchParams(window.location.search);
    const fromQuery = params.get("stock");
    const input = document.getElementById("stockSelect");
    return (input && input.value) || fromQuery || "HBL";
}

async function runPrediction() {
    const symbol = selectedSymbol();
    const timePeriod = document.getElementById("timePeriod").value;
    const button = document.getElementById("predictBtn");
    const banner = document.getElementById("statusBanner");
    if (!symbol) {
        banner.style.display = "block";
        banner.textContent = "Pick a PSX symbol first.";
        return;
    }
    button.disabled = true;
    button.textContent = "Training model...";
    try {
        const response = await fetch(apiUrl(`/predict/${encodeURIComponent(symbol)}?period=${timePeriod}`));
        const result = await response.json();
        if (result.error) throw new Error(result.error);

        if (chartInstance) chartInstance.destroy();
        const ctx = document.getElementById("stockChart").getContext("2d");
        chartInstance = new Chart(ctx, {
            type: "line",
            data: {
                labels: result.dates,
                datasets: [
                    {
                        label: "Close (PKR)",
                        data: result.prices,
                        borderColor: "#0b7a3e",
                        backgroundColor: "rgba(11,122,62,0.12)",
                        tension: 0.2,
                        pointRadius: result.prices.length > 80 ? 0 : 2,
                        fill: true
                    },
                    {
                        label: `Moving Average (${result.ma_period})`,
                        data: result.moving_average,
                        borderColor: "#12324d",
                        borderDash: [6, 4],
                        pointRadius: 0,
                        tension: 0.2
                    },
                    {
                        label: "Trained Linear Regression fit",
                        data: result.regression_line,
                        borderColor: "#c0392b",
                        pointRadius: 0,
                        tension: 0
                    }
                ]
            },
            options: {
                responsive: true,
                plugins: { legend: { labels: { color: "#1d2b36" } } },
                scales: {
                    x: {
                        ticks: {
                            autoSkip: true,
                            maxTicksLimit: 8,
                            maxRotation: 0,
                            minRotation: 0,
                            color: "#5b6b78",
                            callback(value) {
                                return formatChartDate(this.getLabelForValue(value));
                            }
                        }
                    },
                    y: { ticks: { color: "#5b6b78" } }
                }
            }
        });

        document.getElementById("predictedPrice").textContent = `PKR ${result.predicted_next_close}`;
        document.getElementById("trendDirection").textContent = result.trend;
        document.getElementById("trendDirection").className = result.trend === "Upward" ? "positive" : "negative";
        document.getElementById("modelMeta").innerHTML = `
            Trained <code>${result.algorithm}</code> on ${result.samples_train} days
            (tested on ${result.samples_test}).
            Train R² ${result.train_r2} · Test R² ${result.test_r2} · MAE ${result.test_mae} · RMSE ${result.test_rmse}.
            Saved as <code>${result.model_file}</code>.
        `;
        document.getElementById("predictionResult").style.display = "block";
        banner.style.display = "none";
    } catch (error) {
        banner.style.display = "block";
        banner.textContent = error.message || "Prediction failed. Is python app.py running?";
    } finally {
        button.disabled = false;
        button.textContent = "Train model & predict";
    }
}

document.addEventListener("DOMContentLoaded", () => {
    const params = new URLSearchParams(window.location.search);
    const stock = params.get("stock");
    const input = document.getElementById("stockSelect");
    if (stock && input) input.value = stock;
        if (stock) runPrediction();
});
