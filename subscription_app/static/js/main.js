/*
 * SubTrack's small amount of JavaScript. Every feature here is an
 * enhancement: with scripts off, every page still works, every form still
 * submits, and the server still validates everything.
 */
document.addEventListener("DOMContentLoaded", () => {
    setUpTheme();
    setUpAccountMenu();
    setUpConfirmations();
    setUpFilters();
    setUpScanUpload();
    setUpBatchReview();
    setUpInfo();
    setUpTour();
});

/* ------------------------------------------------------------------ theme */

/*
 * Light or dark. Until someone chooses, the page follows the system setting
 * (pure CSS). Choosing stores it in this browser only; the inline script in
 * base.html applies it before the first paint.
 */
function setUpTheme() {
    const button = document.querySelector("[data-theme-toggle]");
    if (!button) {
        return;
    }
    const root = document.documentElement;
    const systemDark = window.matchMedia("(prefers-color-scheme: dark)");

    const current = () => root.dataset.theme || (systemDark.matches ? "dark" : "light");
    const label = () => {
        button.setAttribute("aria-label", current() === "dark" ? "Switch to light mode" : "Switch to dark mode");
        button.title = button.getAttribute("aria-label");
    };

    button.addEventListener("click", () => {
        const next = current() === "dark" ? "light" : "dark";
        root.dataset.theme = next;
        try {
            localStorage.setItem("subtrack-theme", next);
        } catch (error) {
            // Storage blocked: the choice still applies until the page changes.
        }
        label();
    });
    systemDark.addEventListener("change", label);
    label();
}

/* ----------------------------------------------------------- account menu */

function setUpAccountMenu() {
    const menu = document.querySelector(".account-menu");
    if (!menu) {
        return;
    }
    document.addEventListener("click", (event) => {
        if (menu.open && !menu.contains(event.target)) {
            menu.open = false;
        }
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && menu.open) {
            menu.open = false;
            menu.querySelector("summary").focus();
        }
    });
}

/* ---------------------------------------------------------- confirmations */

function setUpConfirmations() {
    document.querySelectorAll("[data-confirm-delete]").forEach((button) => {
        button.addEventListener("click", (event) => {
            const name = button.dataset.confirmDelete || "this subscription";
            if (!confirm(`Delete ${name}? Its payment history goes too, and this cannot be undone.`)) {
                event.preventDefault();
            }
        });
    });

    document.querySelectorAll("[data-confirm-logout]").forEach((button) => {
        button.addEventListener("click", (event) => {
            if (!confirm("Sign out of SubTrack?")) {
                event.preventDefault();
            }
        });
    });
}

/* ---------------------------------------------------------------- filters */

/* Changing a dropdown applies it at once. The search box still waits for
   Enter, so typing is never interrupted by a page load. */
function setUpFilters() {
    document.querySelectorAll("form[data-auto-submit]").forEach((form) => {
        form.querySelectorAll("select").forEach((select) => {
            select.addEventListener("change", () => form.requestSubmit());
        });
    });
}

/* ------------------------------------------------------------ scan upload */

/*
 * The upload page keeps its own list of chosen files, so several picks and
 * drops add up instead of replacing each other, and any file can be removed
 * before reading. The list is written back into the real <input> through a
 * DataTransfer, so the form posts exactly what is shown.
 *
 * Thumbnails are object URLs: a preview of a file on this computer. Nothing
 * leaves the browser until the form is submitted.
 */
function setUpScanUpload() {
    const form = document.querySelector("[data-scan-form]");
    if (!form || typeof DataTransfer === "undefined") {
        return;
    }
    const input = form.querySelector("[data-scan-input]");
    const zone = form.querySelector("[data-dropzone]");
    const picked = form.querySelector("[data-picked]");
    const thumbs = form.querySelector("[data-thumbs]");
    const countLabel = form.querySelector("[data-picked-count]");
    const sizeLabel = form.querySelector("[data-picked-size]");
    const meter = form.querySelector("[data-picked-meter]");
    const problem = form.querySelector("[data-picked-problem]");
    const submit = form.querySelector("[data-scan-submit]");
    const submitText = submit.querySelector("span");
    const busy = document.querySelector("[data-busy]");
    const busyText = document.querySelector("[data-busy-text]");

    const maxFiles = Number(form.dataset.maxFiles) || 20;
    const maxFileBytes = (Number(form.dataset.maxFileMb) || 10) * 1024 * 1024;
    const maxTotalBytes = (Number(form.dataset.maxTotalMb) || 50) * 1024 * 1024;
    const accepted = (input.accept || "").split(",").map((type) => type.trim()).filter(Boolean);

    let files = [];
    let overflow = 0;
    const previews = new Map();

    const key = (file) => `${file.name}|${file.size}|${file.lastModified}`;
    const megabytes = (bytes) => `${(bytes / (1024 * 1024)).toFixed(1)} MB`;

    function problemWith(file) {
        // An empty type means the browser could not tell; the server decides
        // from the bytes, so only a type that is known to be wrong is flagged.
        if (accepted.length && file.type && !accepted.includes(file.type)) {
            return "Not an image this app reads";
        }
        if (file.size > maxFileBytes) {
            return `Over ${megabytes(maxFileBytes)}`;
        }
        return "";
    }

    function add(list) {
        const known = new Set(files.map(key));
        for (const file of list) {
            if (known.has(key(file))) {
                continue;
            }
            if (files.length >= maxFiles) {
                overflow += 1;
                continue;
            }
            files.push(file);
            known.add(key(file));
        }
        render();
    }

    function remove(file) {
        files = files.filter((other) => other !== file);
        const url = previews.get(file);
        if (url) {
            URL.revokeObjectURL(url);
            previews.delete(file);
        }
        overflow = 0;
        render();
    }

    function render() {
        const transfer = new DataTransfer();
        files.forEach((file) => transfer.items.add(file));
        input.files = transfer.files;

        thumbs.replaceChildren();
        let total = 0;
        let bad = 0;
        files.forEach((file) => {
            total += file.size;
            const reason = problemWith(file);
            if (reason) {
                bad += 1;
            }
            const item = document.createElement("li");
            item.className = "thumb" + (reason ? " is-bad" : "");
            if (!previews.has(file) && !reason) {
                previews.set(file, URL.createObjectURL(file));
            }
            const image = document.createElement("img");
            image.alt = "";
            if (previews.has(file)) {
                image.src = previews.get(file);
            }
            const name = document.createElement("span");
            name.className = "thumb-name";
            name.textContent = reason ? `${reason}: ${file.name}` : file.name;
            name.title = file.name;
            const removeButton = document.createElement("button");
            removeButton.type = "button";
            removeButton.className = "thumb-remove";
            removeButton.setAttribute("aria-label", `Remove ${file.name}`);
            removeButton.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';
            removeButton.addEventListener("click", () => remove(file));
            item.append(image, name, removeButton);
            thumbs.append(item);
        });

        const over = total > maxTotalBytes;
        picked.hidden = files.length === 0;
        countLabel.textContent = `${files.length} of ${maxFiles} screenshots`;
        sizeLabel.textContent = `${megabytes(total)} of ${megabytes(maxTotalBytes)}`;
        meter.style.setProperty("--share", `${Math.min(100, (total / maxTotalBytes) * 100)}%`);
        meter.classList.toggle("over", over);

        const notes = [];
        if (overflow) {
            notes.push(`Only ${maxFiles} can be read at once, so ${overflow} more ${overflow === 1 ? "was" : "were"} left out. Scan them next.`);
        }
        if (bad) {
            notes.push(`Remove the ${bad === 1 ? "file" : `${bad} files`} marked in red to continue.`);
        }
        if (over) {
            notes.push(`Together these are over ${megabytes(maxTotalBytes)}. Remove a few, or crop the photos.`);
        }
        problem.hidden = notes.length === 0;
        problem.textContent = notes.join(" ");

        submit.disabled = files.length === 0 || bad > 0 || over;
        submitText.textContent = files.length > 1 ? `Read ${files.length} screenshots` : "Read the image";
    }

    input.addEventListener("change", () => {
        const chosen = Array.from(input.files);
        overflow = 0;
        add(chosen);
    });

    ["dragenter", "dragover"].forEach((name) => zone.addEventListener(name, (event) => {
        event.preventDefault();
        zone.classList.add("is-dragging");
    }));
    ["dragleave", "drop"].forEach((name) => zone.addEventListener(name, () => {
        zone.classList.remove("is-dragging");
    }));
    zone.addEventListener("drop", (event) => {
        event.preventDefault();
        overflow = 0;
        add(Array.from(event.dataTransfer.files));
    });

    picked.querySelector("[data-picked-clear]").addEventListener("click", () => {
        previews.forEach((url) => URL.revokeObjectURL(url));
        previews.clear();
        files = [];
        overflow = 0;
        render();
    });

    form.addEventListener("submit", (event) => {
        if (files.length === 0) {
            event.preventDefault();
            return;
        }
        busyText.textContent = files.length > 1 ? `Reading ${files.length} screenshots…` : "Reading the image…";
        busy.classList.add("is-on");
        submit.disabled = true;
    });

    // Back from the review page restores this page from cache: hide the
    // overlay and allow another go.
    window.addEventListener("pageshow", () => {
        busy.classList.remove("is-on");
        render();
    });

    render();
}

/* ----------------------------------------------------------- batch review */

/*
 * The review list. A ticked row's fields are required and an unticked row
 * is dimmed: "required" cannot be written into the HTML, or an unticked row
 * with an empty category would block saving the rest. The toolbar fills a
 * category or status into ticked rows that are still empty, and the counts
 * and the Save button follow along.
 */
function setUpBatchReview() {
    const form = document.querySelector("[data-review-form]");
    if (!form) {
        return;
    }
    const rows = Array.from(form.querySelectorAll("[data-review-row]"));
    const checkAll = form.querySelector("[data-check-all]");
    const bulk = form.querySelector("[data-bulk]");
    const save = form.querySelector("[data-batch-save]");
    const saveText = save.querySelector("span");
    const readyChip = document.querySelector("[data-count-ready]");
    const needsChip = document.querySelector("[data-count-needs]");

    const tickOf = (row) => row.querySelector("[data-batch-include]");
    const required = (row) => Array.from(row.querySelectorAll("[data-batch-required]"));
    const missing = (row) => required(row).filter((field) => !String(field.value).trim());

    function update() {
        let ticked = 0;
        let needs = 0;
        rows.forEach((row) => {
            const on = tickOf(row).checked;
            row.classList.toggle("is-off", !on);
            required(row).forEach((field) => { field.required = on; });
            if (on) {
                ticked += 1;
                if (missing(row).length) {
                    needs += 1;
                }
            }
        });

        if (checkAll) {
            checkAll.checked = ticked === rows.length;
            checkAll.indeterminate = ticked > 0 && ticked < rows.length;
        }
        readyChip.textContent = `${ticked} ticked`;
        needsChip.hidden = needs === 0;
        needsChip.textContent = `${needs} ${needs === 1 ? "needs" : "need"} details`;
        save.disabled = ticked === 0;
        saveText.textContent = ticked === 1 ? "Save 1 subscription" : `Save ${ticked} subscriptions`;
    }

    if (bulk) {
        bulk.hidden = false;
        const category = bulk.querySelector("[data-bulk-category]");
        const status = bulk.querySelector("[data-bulk-status]");
        bulk.querySelector("[data-bulk-apply]").addEventListener("click", () => {
            rows.filter((row) => tickOf(row).checked).forEach((row) => {
                const fill = (selector, value) => {
                    const field = row.querySelector(selector);
                    if (value && field && !field.value) {
                        field.value = value;
                    }
                };
                fill('[data-field="category"]', category.value);
                fill('[data-field="status"]', status.value);
            });
            update();
        });
    }

    if (checkAll) {
        checkAll.addEventListener("change", () => {
            rows.forEach((row) => { tickOf(row).checked = checkAll.checked; });
            update();
        });
    }

    form.addEventListener("change", update);
    form.addEventListener("input", update);

    // When the browser refuses to submit, bring the first incomplete row
    // into view; with twenty rows it may be far below the Save button.
    form.addEventListener("invalid", (event) => {
        const row = event.target.closest("[data-review-row]");
        if (row) {
            row.scrollIntoView({ block: "center", behavior: "smooth" });
        }
    }, true);

    form.addEventListener("submit", () => {
        save.disabled = true;
        saveText.textContent = "Saving…";
    });

    update();
}

/* ------------------------------------------------------------- info button */

/*
 * The circled "i". CSS opens it on hover where there is a mouse and on
 * keyboard focus; this adds tap-to-toggle for phones, and closes it on a tap
 * elsewhere or Escape.
 */
function setUpInfo() {
    document.querySelectorAll("[data-info]").forEach((info) => {
        const button = info.querySelector(".info-btn");
        const set = (open) => {
            info.classList.toggle("is-open", open);
            button.setAttribute("aria-expanded", String(open));
            if (!open) {
                button.blur(); // otherwise :focus-within keeps it showing
            }
        };
        button.addEventListener("click", (event) => {
            event.stopPropagation();
            set(!info.classList.contains("is-open"));
        });
        document.addEventListener("click", (event) => {
            if (!info.contains(event.target)) {
                set(false);
            }
        });
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") {
                set(false);
            }
        });
    });
}

/* --------------------------------------------------------- first-run tour */

/*
 * A walkthrough for a brand-new account, in the style of a game's first
 * launch: the screen dims, a circle lights up one part of the app, and a card
 * says what it does. Tap the circle or press Next to move on.
 *
 * It opens by itself once per account (the dashboard marks the first visit
 * with [data-tour-auto]); finishing or skipping tells the server, which
 * records it. /dashboard?tour=1 replays it at any time.
 *
 * Each step names a [data-tour] target. The same target can exist twice (the
 * top bar on a computer, the tab bar on a phone), so the visible one is used,
 * and a step whose target is not on screen at all is left out.
 */
const TOUR_STEPS = [
    {
        title: (name) => (name ? `Welcome to SubTrack, ${name}` : "Welcome to SubTrack"),
        text: "A quick look at where everything is. It takes about thirty seconds, and you can skip it.",
        next: "Show me",
    },
    {
        target: "scan",
        title: "Scan your screenshots",
        text: "The fastest way in. Screenshot your billing pages (Netflix, Spotify, your bank's messages) and drop up to 20 here at once. SubTrack reads the service, price and renewal date, and you check every one before anything is saved.",
    },
    {
        target: "add",
        title: "Or add one by hand",
        text: "No screenshot handy? Type a subscription in yourself. It takes a few seconds.",
    },
    {
        target: "subscriptions",
        title: "All your subscriptions",
        text: "Everything you pay for, soonest renewal first, with a countdown to each. Filter by category or status.",
    },
    {
        target: "analytics",
        title: "Where the money goes",
        text: "Spending by category, and what renews over the next six months.",
    },
    {
        target: "theme",
        title: "Light or dark",
        text: "Switch the look whenever you like. This device remembers your choice.",
    },
    {
        target: "help_page",
        title: "Help, any time",
        text: "Every feature is explained here, and you can replay this tour from Help whenever you want.",
    },
    {
        title: "You're all set",
        text: "This page fills in with your monthly and yearly spend as soon as you add your first subscriptions.",
        next: "Start scanning",
        nextHref: "/subscriptions/scan",
        last: true,
    },
];

function setUpTour() {
    const auto = document.querySelector("[data-tour-auto]");
    const params = new URLSearchParams(location.search);
    const replay = params.get("tour") === "1";
    if (!auto && !replay) {
        return;
    }
    if (replay) {
        params.delete("tour");
        const query = params.toString();
        history.replaceState(null, "", location.pathname + (query ? `?${query}` : "") + location.hash);
    }
    const name = auto ? auto.dataset.tourName : "";
    // After the first paint, so every target has its real size.
    requestAnimationFrame(() => runTour({ record: Boolean(auto), name }));
}

function visibleTarget(name) {
    for (const element of document.querySelectorAll(`[data-tour="${name}"]`)) {
        const box = element.getBoundingClientRect();
        if (box.width > 0 && box.height > 0 && getComputedStyle(element).visibility !== "hidden") {
            return element;
        }
    }
    return null;
}

function runTour({ record, name }) {
    const steps = TOUR_STEPS.filter((step) => !step.target || visibleTarget(step.target));
    const returnFocus = document.activeElement;
    let index = 0;

    const overlay = document.createElement("div");
    overlay.className = "tour";
    overlay.innerHTML = `
        <div class="tour-hole"></div>
        <button type="button" class="tour-tap" aria-label="Next step"></button>
        <div class="tour-card" role="dialog" aria-modal="true" aria-labelledby="tour-title"
             aria-describedby="tour-text" tabindex="-1">
            <div class="tour-step"></div>
            <h2 id="tour-title"></h2>
            <p id="tour-text"></p>
            <p class="tour-hint"></p>
            <div class="tour-dots" aria-hidden="true"></div>
            <div class="tour-actions">
                <button type="button" class="btn btn-ghost btn-sm tour-skip">Skip tour</button>
                <button type="button" class="btn btn-secondary btn-sm tour-back">Back</button>
                <button type="button" class="btn btn-primary btn-sm tour-next">Next</button>
            </div>
        </div>`;
    document.body.append(overlay);

    const hole = overlay.querySelector(".tour-hole");
    const tap = overlay.querySelector(".tour-tap");
    const card = overlay.querySelector(".tour-card");
    const stepLabel = card.querySelector(".tour-step");
    const title = card.querySelector("h2");
    const text = card.querySelector("#tour-text");
    const hint = card.querySelector(".tour-hint");
    const dots = card.querySelector(".tour-dots");
    const back = card.querySelector(".tour-back");
    const next = card.querySelector(".tour-next");
    const skip = card.querySelector(".tour-skip");

    dots.innerHTML = steps.map(() => "<i></i>").join("");

    function place() {
        const step = steps[index];
        const target = step.target ? visibleTarget(step.target) : null;
        const cardBox = card.getBoundingClientRect();
        const margin = 16;

        if (!target) {
            hole.classList.add("is-empty");
            Object.assign(hole.style, { left: "50%", top: "50%", width: "0px", height: "0px" });
            tap.hidden = true;
            card.style.left = `${Math.max(margin, (innerWidth - cardBox.width) / 2)}px`;
            card.style.top = `${Math.max(margin, (innerHeight - cardBox.height) / 2)}px`;
            return;
        }

        const box = target.getBoundingClientRect();
        const size = Math.max(52, Math.max(box.width, box.height) + 22);
        const cx = box.left + box.width / 2;
        const cy = box.top + box.height / 2;
        const square = {
            left: `${cx - size / 2}px`, top: `${cy - size / 2}px`, width: `${size}px`, height: `${size}px`,
        };
        hole.classList.remove("is-empty");
        Object.assign(hole.style, square);
        tap.hidden = false;
        Object.assign(tap.style, square);

        // Below the circle if it fits, otherwise above it (a tab bar target).
        let top = cy + size / 2 + 14;
        if (top + cardBox.height > innerHeight - margin) {
            top = cy - size / 2 - 14 - cardBox.height;
        }
        top = Math.max(margin, Math.min(top, innerHeight - cardBox.height - margin));
        const left = Math.max(margin, Math.min(cx - cardBox.width / 2, innerWidth - cardBox.width - margin));
        card.style.left = `${left}px`;
        card.style.top = `${top}px`;
    }

    function show(newIndex) {
        index = newIndex;
        const step = steps[index];
        const target = step.target ? visibleTarget(step.target) : null;
        // Bring a target in the page body into view; the bars are always on screen.
        if (target && !target.closest(".topbar, .bottom-nav")) {
            const box = target.getBoundingClientRect();
            if (box.top < 80 || box.bottom > innerHeight - 20) {
                target.scrollIntoView({ block: "center" });
            }
        }
        stepLabel.textContent = `Step ${index + 1} of ${steps.length}`;
        title.textContent = typeof step.title === "function" ? step.title(name) : step.title;
        text.textContent = step.text;
        hint.textContent = target ? "Tap the circle or press Next." : "";
        hint.hidden = !target;
        back.hidden = index === 0;
        next.textContent = step.next || (index === steps.length - 1 ? "Done" : "Next");
        skip.textContent = step.last ? "Close" : "Skip tour";
        dots.querySelectorAll("i").forEach((dot, dotIndex) => dot.classList.toggle("is-on", dotIndex === index));
        place();
        card.focus();
    }

    function finish(goTo) {
        window.removeEventListener("resize", onMove);
        window.removeEventListener("scroll", onMove, true);
        document.removeEventListener("keydown", onKey, true);
        overlay.remove();
        if (record) {
            const token = document.querySelector('meta[name="csrf-token"]');
            fetch("/tour/complete", {
                method: "POST",
                credentials: "same-origin",
                keepalive: true, // survives the page changing straight after
                headers: { "X-CSRF-Token": token ? token.content : "" },
            }).catch(() => {});
        }
        if (goTo) {
            location.href = goTo;
        } else if (returnFocus && returnFocus.focus) {
            returnFocus.focus();
        }
    }

    function forward() {
        if (index === steps.length - 1) {
            finish(steps[index].nextHref);
        } else {
            show(index + 1);
        }
    }

    let frame = 0;
    function onMove() {
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(place);
    }

    function onKey(event) {
        if (event.key === "Escape") {
            event.preventDefault();
            finish();
        } else if (event.key === "ArrowRight") {
            event.preventDefault();
            forward();
        } else if (event.key === "ArrowLeft" && index > 0) {
            event.preventDefault();
            show(index - 1);
        } else if (event.key === "Tab") {
            // Keep focus inside the card while the tour is open.
            const focusable = Array.from(card.querySelectorAll("button:not([hidden])"));
            const first = focusable[0];
            const last = focusable[focusable.length - 1];
            if (event.shiftKey && (document.activeElement === first || document.activeElement === card)) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first.focus();
            }
        }
    }

    next.addEventListener("click", forward);
    tap.addEventListener("click", forward);
    back.addEventListener("click", () => show(index - 1));
    skip.addEventListener("click", () => finish());
    window.addEventListener("resize", onMove);
    window.addEventListener("scroll", onMove, true);
    document.addEventListener("keydown", onKey, true);

    show(0);
}
