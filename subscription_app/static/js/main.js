document.addEventListener("DOMContentLoaded", () => {
    const deleteButtons = document.querySelectorAll("[data-confirm-delete]");
    deleteButtons.forEach((button) => {
        button.addEventListener("click", (event) => {
            const confirmed = confirm("Delete this subscription?");
            if (!confirmed) {
                event.preventDefault();
            }
        });
    });

    const logoutLinks = document.querySelectorAll("[data-confirm-logout]");
    logoutLinks.forEach((link) => {
        link.addEventListener("click", (event) => {
            const confirmed = confirm("Do you want to logout?");
            if (!confirmed) {
                event.preventDefault();
            }
        });
    });

    // Categorical palette. Categories are unordered, so these are distinct
    // hues rather than a gradient — but held at a similar lightness so no
    // single bar reads as more important than the others.
    const palette = ["#f0b429", "#9b8cf8", "#3fc0a0", "#f26d78", "#5aa9e6"];

    // Matches the page's font stack, so chart labels look like the rest of
    // the interface rather than like a screenshot pasted into it.
    const CHART_FONT = "13px 'Segoe UI', -apple-system, BlinkMacSystemFont, "
        + "'Helvetica Neue', Arial, sans-serif";

    function readCanvasData(canvas) {
        return {
            labels: JSON.parse(canvas.dataset.labels || "[]"),
            values: JSON.parse(canvas.dataset.values || "[]")
        };
    }

    function prepareCanvas(canvas, height = 260) {
        const rect = canvas.parentElement.getBoundingClientRect();
        canvas.width = Math.max(320, rect.width - 36);
        canvas.height = height;
        return canvas.getContext("2d");
    }

    function drawBarChart(canvas) {
        const { labels, values } = readCanvasData(canvas);
        const context = prepareCanvas(canvas);
        context.clearRect(0, 0, canvas.width, canvas.height);
        context.fillStyle = "#f2f2f4";
        context.font = CHART_FONT;

        const maxValue = Math.max(...values, 1);
        const chartTop = 24;
        const chartBottom = 205;
        const itemCount = Math.max(values.length, 1);
        const barWidth = Math.max(28, (canvas.width - 40) / itemCount - 18);

        values.forEach((value, index) => {
            const x = 22 + index * (barWidth + 18);
            const height = (value / maxValue) * (chartBottom - chartTop);
            const y = chartBottom - height;

            context.fillStyle = palette[index % palette.length];
            context.fillRect(x, y, barWidth, height);
            context.fillStyle = "#f2f2f4";
            context.fillText(`Rs. ${value}`, x, Math.max(14, y - 8));
            context.fillStyle = "#9d9da8";
            context.fillText(labels[index] || "", x, 238);
        });
    }

    function drawDonutChart(canvas) {
        const { labels, values } = readCanvasData(canvas);
        const context = prepareCanvas(canvas, 250);
        const total = values.reduce((sum, value) => sum + value, 0) || 1;
        const cx = canvas.width / 2 - 40;
        const cy = 118;
        const radius = 82;
        let start = -Math.PI / 2;

        context.clearRect(0, 0, canvas.width, canvas.height);

        values.forEach((value, index) => {
            const angle = (value / total) * Math.PI * 2;
            context.beginPath();
            context.moveTo(cx, cy);
            context.arc(cx, cy, radius, start, start + angle);
            context.closePath();
            context.fillStyle = palette[index % palette.length];
            context.fill();
            start += angle;
        });

        context.globalCompositeOperation = "destination-out";
        context.beginPath();
        context.arc(cx, cy, 48, 0, Math.PI * 2);
        context.fill();
        context.globalCompositeOperation = "source-over";

        context.fillStyle = "#f2f2f4";
        context.font = CHART_FONT.replace("13px", "600 23px");
        context.textAlign = "center";
        context.fillText(String(total), cx, cy + 8);

        context.textAlign = "left";
        context.font = CHART_FONT;
        labels.forEach((label, index) => {
            const y = 58 + index * 30;
            context.fillStyle = palette[index % palette.length];
            context.fillRect(canvas.width - 150, y - 10, 14, 14);
            context.fillStyle = "#f2f2f4";
            context.fillText(`${label}: ${values[index]}`, canvas.width - 126, y + 2);
        });
    }

    function drawWormGraph(canvas) {
        const { labels, values } = readCanvasData(canvas);
        const context = prepareCanvas(canvas, 250);
        const maxValue = Math.max(...values, 1);
        const minX = 30;
        const maxX = canvas.width - 26;
        const minY = 38;
        const maxY = 190;
        const count = Math.max(values.length - 1, 1);

        context.clearRect(0, 0, canvas.width, canvas.height);
        context.strokeStyle = "rgba(255,255,255,0.08)";
        context.lineWidth = 1;
        for (let i = 0; i < 4; i += 1) {
            const y = minY + i * ((maxY - minY) / 3);
            context.beginPath();
            context.moveTo(minX, y);
            context.lineTo(maxX, y);
            context.stroke();
        }

        const points = values.map((value, index) => {
            const x = minX + index * ((maxX - minX) / count);
            const y = maxY - (value / maxValue) * (maxY - minY);
            return { x, y, value };
        });

        context.strokeStyle = palette[0];
        context.lineWidth = 8;
        context.lineCap = "round";
        context.lineJoin = "round";
        context.beginPath();
        points.forEach((point, index) => {
            if (index === 0) {
                context.moveTo(point.x, point.y);
            } else {
                const previous = points[index - 1];
                const midX = (previous.x + point.x) / 2;
                context.quadraticCurveTo(previous.x, previous.y, midX, (previous.y + point.y) / 2);
                context.quadraticCurveTo(point.x, point.y, point.x, point.y);
            }
        });
        context.stroke();

        context.fillStyle = "#f2f2f4";
        context.font = CHART_FONT.replace("13px", "12px");
        context.textAlign = "center";
        points.forEach((point, index) => {
            context.beginPath();
            context.arc(point.x, point.y, 5, 0, Math.PI * 2);
            context.fillStyle = "#0a0a0c";
            context.fill();
            context.strokeStyle = palette[0];
            context.lineWidth = 2;
            context.stroke();
            context.fillStyle = "#9d9da8";
            context.fillText(labels[index] || "", point.x, 222);
            context.fillStyle = "#f2f2f4";
            context.fillText(`Rs. ${point.value}`, point.x, Math.max(18, point.y - 14));
        });
    }

    const charts = [
        ["expenseChart", drawBarChart],
        ["statusDonut", drawDonutChart],
        ["renewalWorm", drawWormGraph]
    ];

    function drawAllCharts() {
        charts.forEach(([id, draw]) => {
            const canvas = document.getElementById(id);
            if (canvas) {
                draw(canvas);
            }
        });
    }

    drawAllCharts();
    window.addEventListener("resize", drawAllCharts);
});

/*
 * Scanning. Two small behaviours, both progressive: without JavaScript the
 * forms still submit and the server still validates everything.
 *
 * 1. While images are being read the button says so. A batch of ten takes a
 *    few seconds, and a button that looks idle invites a second click.
 * 2. On the batch review, a ticked card's fields are required and an unticked
 *    card is dimmed. "required" cannot be written into the HTML, or an
 *    unticked card with an empty category would block saving the others.
 */
document.addEventListener("DOMContentLoaded", () => {
    const scanForm = document.querySelector(".scan-form");
    if (scanForm) {
        const input = scanForm.querySelector("[data-scan-input]");
        const button = scanForm.querySelector("[data-scan-submit]");
        const label = button.textContent;
        scanForm.addEventListener("submit", () => {
            const count = input && input.files ? input.files.length : 1;
            button.disabled = true;
            button.textContent = count > 1 ? `Reading ${count} images…` : "Reading the image…";
        });
        // Back from the review page restores this page from cache, button
        // and all; put it back as it was.
        window.addEventListener("pageshow", () => {
            button.disabled = false;
            button.textContent = label;
        });
    }

    document.querySelectorAll(".batch-card").forEach((card) => {
        const tick = card.querySelector("[data-batch-include]");
        const fields = card.querySelectorAll("[data-batch-required]");
        const sync = () => {
            fields.forEach((field) => { field.required = tick.checked; });
            card.classList.toggle("batch-card-off", !tick.checked);
        };
        tick.addEventListener("change", sync);
        sync();
    });
});
