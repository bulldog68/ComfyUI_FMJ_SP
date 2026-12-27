// ComfyUI_FMJ_SP/js/fmj_sp_pro_frontend.js
// Interface de « ⚡ FMJ-Speed-Prompt Pro » :
//  - un menu déroulant par CSV, construit dynamiquement (sans redémarrer ComfyUI)
//  - gestionnaire de catégories / fichiers CSV (création, suppression)
//  - filtre par catégorie, masquage des « disabled », Reset All
// Les choix sont transmis au backend via le champ texte masqué « selections » (JSON).
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODE_NAME = "FMJ_SpeedPromptPro";
const LLM_NODE_NAMES = ["FMJ_LLMPrompt", "FMJ_LLMStudio"];
const MODES = ["disabled", "random", "increment", "decrement"];
const ALL = "(toutes)";

/* ------------------------------------------------------------------ API --- */
async function fetchTree() {
    const r = await api.fetchApi("/fmj_sp/tree");
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return await r.json();
}

async function post(path, body) {
    const r = await api.fetchApi(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    let data = {};
    try { data = await r.json(); } catch (e) { /* pas de JSON */ }
    if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
    return data;
}

function proNodes() {
    return (app.graph?._nodes || []).filter((n) => n.comfyClass === NODE_NAME);
}

function refreshAllNodes(tree) {
    proNodes().forEach((n) => n.fmjRefresh?.(tree));
    // le node LLM n'a que des listes : ComfyUI sait les rafraîchir
    if ((app.graph?._nodes || []).some((n) => LLM_NODE_NAMES.includes(n.comfyClass))) app.refreshComboInNodes?.();
}

/* ------------------------------------------------------------ DOM helper --- */
function h(tag, props = {}, ...children) {
    const el = document.createElement(tag);
    const { style, ...rest } = props;
    if (style) Object.assign(el.style, style);
    Object.assign(el, rest);
    for (const c of children.flat()) {
        if (c == null) continue;
        el.append(c.nodeType ? c : document.createTextNode(String(c)));
    }
    return el;
}

const BTN = {
    background: "#3a3a3a", color: "#ddd", border: "1px solid #555", borderRadius: "4px",
    padding: "3px 9px", cursor: "pointer", fontSize: "12px", marginLeft: "6px",
};
const INPUT = {
    background: "#222", color: "#ddd", border: "1px solid #555", borderRadius: "4px",
    padding: "4px 6px", fontSize: "13px",
};

function button(label, onclick, extraStyle = {}) {
    return h("button", { textContent: label, onclick, style: { ...BTN, ...extraStyle } });
}

function withTitle(el, title) { el.title = title; return el; }

// Bouton de suppression à double clic : 1er clic = « Confirmer ? », 2e clic = action
function dangerButton(label, action, title = "") {
    let armed = false, timer = null;
    const b = button(label, async () => {
        if (!armed) {
            armed = true;
            b.textContent = "Confirmer ?";
            b.style.background = "#8b2d2d";
            timer = setTimeout(() => {
                armed = false; b.textContent = label; b.style.background = BTN.background;
            }, 3500);
            return;
        }
        clearTimeout(timer);
        await action();
    });
    if (title) b.title = title;
    return b;
}

/* ------------------------------------------------- Découpage du texte collé --- */
// single   : tout le texte = 1 prompt (retours à la ligne conservés)
// per_line : chaque ligne = 1 prompt
// blank    : blocs séparés par une ligne vide = 1 prompt chacun (multilignes possibles)
function splitText(text, mode) {
    const t = text.replace(/\r\n?/g, "\n");
    let parts;
    if (mode === "per_line") parts = t.split("\n");
    else if (mode === "blank") parts = t.split(/\n[ \t]*\n/);
    else parts = [t];
    return parts.map((p) => p.trim()).filter((p) => p.length);
}

/* ------------------------------------------------------------ Gestionnaire --- */
let managerOpen = false;

function openManager() {
    if (managerOpen) return;
    managerOpen = true;

    const status = h("div", { style: { minHeight: "18px", fontSize: "12px", margin: "6px 0" } });
    const body = h("div", { style: { overflowY: "auto", flex: "1 1 auto", paddingRight: "4px" } });
    const openForms = new Set();   // catégories dont le formulaire « nouveau CSV » est ouvert
    let tree = null;

    const say = (msg, isError = false) => {
        status.textContent = msg;
        status.style.color = isError ? "#ff7b7b" : "#7fd67f";
    };

    async function run(fn, okMessage) {
        try {
            const result = await fn();
            say(typeof okMessage === "function" ? okMessage(result) : okMessage);
            tree = await fetchTree();
            render();
            refreshAllNodes(tree);
        } catch (e) {
            say(e.message || String(e), true);
        }
    }

    function renderList() {
        body.replaceChildren();

        // --- nouvelle catégorie
        const catInput = h("input", { type: "text", placeholder: "Nom de la nouvelle catégorie",
                                      style: { ...INPUT, flex: "1 1 auto" } });
        const createCat = () => run(
            () => post("/fmj_sp/category/create", { name: catInput.value }),
            (r) => `Catégorie « ${r.category} » créée.`);
        catInput.addEventListener("keydown", (ev) => { if (ev.key === "Enter") createCat(); });
        body.append(h("div", { style: { display: "flex", gap: "6px", marginBottom: "12px" } },
            catInput, button("➕ Créer la catégorie", createCat)));

        // --- catégories et fichiers
        for (const cat of tree.categories) {
            const header = h("div", {
                style: { display: "flex", alignItems: "center", background: "#333", padding: "5px 8px",
                         borderRadius: "4px", marginTop: "8px", fontWeight: "bold" } },
                h("span", { style: { flex: "1 1 auto" } },
                  `📁 ${cat.name}`, h("span", { style: { fontWeight: "normal", color: "#999" } },
                  `  (${cat.files.length} fichier${cat.files.length > 1 ? "s" : ""})`)),
                button("➕ CSV", () => {
                    openForms.has(cat.name) ? openForms.delete(cat.name) : openForms.add(cat.name);
                    render();
                }),
                cat.virtual ? null : dangerButton("🗑 Catégorie", () => run(
                    () => post("/fmj_sp/category/delete", { name: cat.name }),
                    (r) => `Catégorie « ${r.category} » supprimée (${r.files_moved_to_trash} fichier(s) `
                         + `déplacé(s) dans csv/.trash).`)));
            body.append(header);

            if (openForms.has(cat.name)) {
                const nameInput = h("input", { type: "text", placeholder: "Nom du fichier (sans .csv)",
                                               style: { ...INPUT, width: "100%", boxSizing: "border-box" } });
                const linesArea = h("textarea", {
                    placeholder: "Collez ici votre texte (facultatif : vous pourrez aussi éditer le CSV à la main)",
                    rows: 6, style: { ...INPUT, width: "100%", boxSizing: "border-box", marginTop: "6px",
                                      resize: "vertical" } });

                // Comment découper le texte en prompts (un prompt = une ligne du CSV)
                const radioName = `fmj-mode-${cat.name}`;
                const counter = h("span", { style: { color: "#9ad", fontSize: "12px", marginLeft: "8px" } });
                const radios = [];
                const modeOf = () => radios.find((r) => r.checked)?.value || "single";
                const splitPrompts = () => splitText(linesArea.value, modeOf());
                const updateCounter = () => {
                    const n = splitPrompts().length;
                    counter.textContent = `→ ${n} prompt${n > 1 ? "s" : ""}`;
                };
                const radio = (value, label, checked) => {
                    const input = h("input", { type: "radio", name: radioName, value, checked,
                                               onchange: updateCounter, style: { marginRight: "6px" } });
                    radios.push(input);
                    return h("label", { style: { display: "block", margin: "2px 0", cursor: "pointer" } },
                             input, label);
                };
                linesArea.addEventListener("input", updateCounter);

                const create = () => run(
                    () => post("/fmj_sp/file/create", {
                        category: cat.virtual ? "" : cat.name,
                        name: nameInput.value,
                        lines: splitPrompts(),
                    }).then((r) => { openForms.delete(cat.name); return r; }),
                    (r) => `Fichier « ${r.file}.csv » créé (${r.lines} prompt${r.lines > 1 ? "s" : ""}).`);
                body.append(h("div", { style: { padding: "8px", background: "#262626", borderRadius: "4px",
                                                margin: "4px 0 4px 14px" } },
                    nameInput, linesArea,
                    h("div", { style: { marginTop: "6px", fontSize: "12px" } },
                      radio("single", "Un seul prompt : tout le texte (même sur plusieurs lignes) = 1 prompt", true),
                      radio("per_line", "Plusieurs prompts : une ligne = un prompt", false),
                      radio("blank", "Plusieurs prompts multilignes : séparés par une ligne vide", false)),
                    h("div", { style: { marginTop: "6px", textAlign: "right" } },
                      counter, button("Annuler", () => { openForms.delete(cat.name); render(); }),
                      button("✅ Créer le CSV", create))));
                updateCounter();
            }

            for (const file of cat.files) {
                body.append(h("div", {
                    style: { display: "flex", alignItems: "center", padding: "3px 8px 3px 22px",
                             borderBottom: "1px solid #2c2c2c" } },
                    h("span", { style: { flex: "1 1 auto", overflow: "hidden", textOverflow: "ellipsis",
                                         whiteSpace: "nowrap" } }, `📄 ${file.name}`),
                    h("span", { style: { color: "#999", fontSize: "12px" } },
                      `${file.lines.length} prompt${file.lines.length > 1 ? "s" : ""}`),
                    withTitle(button("✏️", () => openEditor(cat, file)), "Modifier le contenu de ce CSV"),
                    file.lines.length > 1 ? dangerButton("🧩", () => run(
                        () => post("/fmj_sp/file/merge", {
                            category: cat.virtual ? "" : cat.name, name: file.name }),
                        (r) => `« ${r.file}.csv » : ${r.merged_lines} lignes fusionnées en 1 prompt `
                             + `(original conservé dans csv/.trash).`),
                        "Fusionner toutes les lignes en UN seul prompt (répare un prompt découpé)") : null,
                    dangerButton("🗑", () => run(
                        () => post("/fmj_sp/file/delete", {
                            category: cat.virtual ? "" : cat.name, name: file.name }),
                        (r) => `Fichier « ${r.file}.csv » supprimé (déplacé dans csv/.trash).`))));
            }
        }
    }


    // ------------------------------------------------------------ Éditeur de CSV --- //
    let editor = null;   // {category, virtual, name, items, version, dirty, filter}
    const PAGE = 200;    // prompts affichés à la fois (le filtre permet d'atteindre les autres)

    function render() { editor ? renderEditor() : renderList(); }

    async function openEditor(cat, file) {
        try {
            const r = await api.fetchApi(`/fmj_sp/file/read?category=${encodeURIComponent(cat.virtual ? "" : cat.name)}`
                                         + `&name=${encodeURIComponent(file.name)}`);
            const data = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
            editor = { category: cat.virtual ? "" : cat.name, label: cat.name, virtual: cat.virtual,
                       name: file.name, items: data.items, version: data.version, dirty: false, filter: "" };
            say("");
            render();
        } catch (e) {
            say(e.message || String(e), true);
        }
    }

    async function saveEditor() {
        const ed = editor;
        try {
            const r = await post("/fmj_sp/file/save", {
                category: ed.category, name: ed.name, version: ed.version,
                items: ed.items.map((it) => ({ prompt: it.prompt, extra: it.extra })),
            });
            ed.version = r.version;
            ed.dirty = false;
            ed.items = ed.items.filter((it) => it.prompt.trim() || it.extra.length);
            say(`✅ « ${r.file}.csv » enregistré (${r.prompts} prompt${r.prompts > 1 ? "s" : ""}). `
                + `Ancienne version conservée dans csv/.trash.`);
            tree = await fetchTree();
            refreshAllNodes(tree);
            renderEditor();
        } catch (e) {
            say(e.message || String(e), true);
        }
    }

    function leaveEditor() {
        editor = null;
        fetchTree().then((t) => { tree = t; render(); });
    }

    function renderEditor() {
        const ed = editor;
        body.replaceChildren();

        const dirtyMark = h("span", { style: { color: "#f0b85a", marginLeft: "8px", fontSize: "12px" } });
        const countMark = h("span", { style: { color: "#999", fontSize: "12px", marginLeft: "8px" } });
        const refreshMarks = () => {
            dirtyMark.textContent = ed.dirty ? "● modifications non enregistrées" : "";
            const n = ed.items.length;
            countMark.textContent = `${n} prompt${n > 1 ? "s" : ""}`;
        };
        const markDirty = () => { ed.dirty = true; closeArmed = false; refreshMarks(); };

        // « Retour » : si des modifications sont en cours, il faut cliquer deux fois
        let backArmed = false, backTimer = null;
        const back = button("← Retour", () => {
            if (!ed.dirty) return leaveEditor();
            if (!backArmed) {
                backArmed = true;
                back.textContent = "Abandonner les modifications ?";
                back.style.background = "#8b2d2d";
                backTimer = setTimeout(() => {
                    backArmed = false; back.textContent = "← Retour"; back.style.background = BTN.background;
                }, 3500);
                return;
            }
            clearTimeout(backTimer);
            leaveEditor();
        }, { marginLeft: "0" });

        const save = button("💾 Enregistrer", saveEditor, { background: "#2d6a3a", borderColor: "#3f8f50" });
        save.title = "Ctrl+S";

        const filterInput = h("input", { type: "text", placeholder: "🔍 Filtrer les prompts…",
                                         value: ed.filter, style: { ...INPUT, flex: "1 1 auto" } });
        const addBtn = button("➕ Ajouter un prompt", () => {
            ed.filter = ""; filterInput.value = "";
            ed.items.push({ prompt: "", extra: [] });
            markDirty();
            renderItems(true);
        });

        body.append(
            h("div", { style: { display: "flex", alignItems: "center", marginBottom: "8px" } },
              back,
              h("span", { style: { flex: "1 1 auto", fontWeight: "bold", marginLeft: "10px",
                                   overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" } },
                `✏️ ${ed.virtual ? "" : ed.label + " › "}${ed.name}`),
              countMark, dirtyMark),
            h("div", { style: { display: "flex", gap: "6px", marginBottom: "8px" } },
              filterInput, addBtn, save));

        const list = h("div");
        body.append(list);
        body.append(h("div", { style: { color: "#888", fontSize: "11px", marginTop: "8px" } },
            "Un prompt peut tenir sur plusieurs lignes. Les modifications ne sont écrites qu'au clic sur ",
            "« Enregistrer » ; l'ancienne version est conservée dans csv/.trash (20 dernières)."));

        function renderItems(focusLast = false) {
            list.replaceChildren();
            const q = ed.filter.trim().toLowerCase();
            const visible = [];
            ed.items.forEach((it, i) => { if (!q || it.prompt.toLowerCase().includes(q)) visible.push(i); });
            const canMove = !q;

            visible.slice(0, PAGE).forEach((idx) => {
                const it = ed.items[idx];
                const ta = h("textarea", {
                    value: it.prompt, rows: Math.min(10, Math.max(2, it.prompt.split("\n").length)),
                    placeholder: "Texte du prompt…",
                    style: { ...INPUT, flex: "1 1 auto", resize: "vertical", minWidth: "0", boxSizing: "border-box" },
                    oninput: () => { it.prompt = ta.value; markDirty(); } });

                const side = h("div", { style: { display: "flex", flexDirection: "column", marginLeft: "6px" } },
                    button("▲", () => { [ed.items[idx - 1], ed.items[idx]] = [ed.items[idx], ed.items[idx - 1]];
                                        markDirty(); renderItems(); },
                           { margin: "0 0 3px 0", padding: "1px 7px" }),
                    button("▼", () => { [ed.items[idx + 1], ed.items[idx]] = [ed.items[idx], ed.items[idx + 1]];
                                        markDirty(); renderItems(); },
                           { margin: "0 0 3px 0", padding: "1px 7px" }),
                    button("🗑", () => { ed.items.splice(idx, 1); markDirty(); renderItems(); },
                           { margin: "0", padding: "1px 7px" }));
                const [up, down] = side.querySelectorAll("button");
                up.disabled = !canMove || idx === 0;
                down.disabled = !canMove || idx === ed.items.length - 1;
                up.title = "Monter"; down.title = "Descendre"; side.lastChild.title = "Supprimer ce prompt";
                if (!canMove) { up.title = down.title = "Effacez le filtre pour réordonner"; }

                const row = h("div", { style: { marginBottom: "6px" } },
                    h("div", { style: { display: "flex", alignItems: "flex-start" } },
                      h("span", { style: { width: "34px", color: "#777", fontSize: "11px", paddingTop: "6px",
                                           flex: "0 0 auto" } }, `#${idx + 1}`),
                      ta, side));

                if (it.extra.length) {
                    row.append(h("div", { style: { marginLeft: "34px", marginTop: "2px", fontSize: "11px", color: "#f0b85a" } },
                        `⚠️ ${it.extra.length} colonne(s) après une virgule non protégée (conservées, non utilisées par le node). `,
                        button("Intégrer au prompt", () => {
                            it.prompt = [it.prompt, ...it.extra].join(",");
                            it.extra = []; markDirty(); renderItems();
                        }, { margin: "0 0 0 4px", padding: "0 6px", fontSize: "11px" })));
                }
                list.append(row);
            });

            if (visible.length > PAGE) {
                list.append(h("div", { style: { color: "#999", padding: "6px 0" } },
                    `… ${visible.length - PAGE} autre(s) prompt(s) non affiché(s) : utilisez le filtre pour les atteindre.`));
            }
            if (!visible.length) {
                list.append(h("div", { style: { color: "#999", padding: "10px 0" } },
                    ed.items.length ? "Aucun prompt ne correspond au filtre."
                                    : "Ce fichier est vide : cliquez sur « Ajouter un prompt »."));
            }
            if (focusLast) {
                const areas = list.querySelectorAll("textarea");
                const last = areas[areas.length - 1];
                last?.focus();
                last?.scrollIntoView?.({ block: "nearest" });
            }
        }

        filterInput.addEventListener("input", () => { ed.filter = filterInput.value; renderItems(); });
        refreshMarks();
        renderItems();
    }

    let closeArmed = false;
    const close = () => {
        managerOpen = false;
        document.removeEventListener("keydown", onKey, true);
        overlay.remove();
    };
    // Fermer avec des modifications non enregistrées : un second essai est nécessaire
    const requestClose = () => {
        if (editor?.dirty && !closeArmed) {
            closeArmed = true;
            say("⚠️ Modifications non enregistrées : fermez à nouveau pour les abandonner.", true);
            return;
        }
        close();
    };
    const onKey = (ev) => {
        if (ev.key === "Escape") { ev.stopPropagation(); requestClose(); }
        else if (editor && (ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
            ev.preventDefault(); ev.stopPropagation(); saveEditor();
        }
    };

    const panel = h("div", {
        style: { background: "#1e1e1e", color: "#ddd", border: "1px solid #555", borderRadius: "8px",
                 padding: "14px", width: "min(640px, 92vw)", maxHeight: "82vh", display: "flex",
                 flexDirection: "column", fontFamily: "sans-serif", fontSize: "13px",
                 boxShadow: "0 8px 30px rgba(0,0,0,.6)" } },
        h("div", { style: { display: "flex", alignItems: "center", marginBottom: "8px" } },
            h("div", { style: { flex: "1 1 auto", fontSize: "16px", fontWeight: "bold" } },
              "🛠 Catégories & fichiers CSV"),
            button("✖ Fermer", requestClose)),
        h("div", { style: { color: "#999", fontSize: "12px", marginBottom: "8px" } },
          "Les suppressions sont déplacées dans le dossier csv/.trash (récupérables à la main). ",
          "La catégorie « Général » correspond aux fichiers situés directement dans csv/."),
        body, status);

    const overlay = h("div", {
        style: { position: "fixed", inset: "0", background: "rgba(0,0,0,.55)", zIndex: "10000",
                 display: "flex", alignItems: "center", justifyContent: "center" },
        onmousedown: (ev) => { if (ev.target === overlay) requestClose(); } }, panel);
    document.addEventListener("keydown", onKey, true);
    document.body.append(overlay);

    fetchTree().then((t) => { tree = t; render(); })
               .catch((e) => say(`Impossible de charger les catégories : ${e.message}`, true));
}

/* ------------------------------------------- Node LLM : menu « Catégorie » --- */
const categoryOf = (label) => (String(label).includes(" › ") ? String(label).split(" › ")[0] : "");

function addCategoryFilter(node) {
    const tpl = node.widgets?.find((w) => w.name === "template");
    const cat = node.widgets?.find((w) => w.name === "category");
    if (!tpl || !cat) return;
    let all = tpl.options.values || [];
    cat.label = "Catégorie";
    const original = cat.callback;
    cat.callback = function () {
        original?.apply(this, arguments);
        const list = tpl.options.values;
        if (!list.includes(tpl.value)) tpl.value = list.find(categoryOf) ?? list[0];
        node.setDirtyCanvas(true, true);
    };
    // la liste des prompts est filtrée ; « R » (rafraîchissement) continue de remplacer la liste complète
    Object.defineProperty(tpl.options, "values", { configurable: true, enumerable: true,
        set: (v) => { all = v; },
        get: () => (cat.value === ALL ? all : all.filter((v) => !categoryOf(v) || categoryOf(v) === cat.value)) });
}

/* ------------------------------------------------------------------- Node --- */
app.registerExtension({
    name: "FMJ.SP.Pro",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (LLM_NODE_NAMES.includes(nodeData.name)) {
            const created = nodeType.prototype.onNodeCreated;
            nodeType.prototype.onNodeCreated = function () {
                const result = created?.apply(this, arguments);
                addCategoryFilter(this);
                this.addWidget("button", "🛠 Gérer catégories & CSV", null, () => openManager(), { serialize: false });
                return result;
            };
        }
        if (nodeData.name !== NODE_NAME) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated?.apply(this, arguments);
            const node = this;

            node.fmjToken = 0;
            node.fmjHiddenCount = 0;
            node.fmjToggle = node.widgets?.find((w) => w.name === "toggle_visibility") || null;
            node.fmjSelections = node.widgets?.find((w) => w.name === "selections") || null;

            // Champ JSON technique : masqué (il reste enregistré dans le workflow)
            if (node.fmjSelections) {
                node.fmjSelections.hidden = true;
                node.fmjSelections.computeSize = () => [0, -4];
            }

            if (node.fmjToggle) {
                const original = node.fmjToggle.callback;
                node.fmjToggle.callback = function () {
                    original?.apply(this, arguments);
                    setTimeout(() => node.fmjApplyVisibility(), 50);
                };
            }

            // Widgets propres à l'interface (non envoyés au backend : serialize:false)
            node.fmjFilter = node.addWidget("combo", "Afficher", ALL, () => node.fmjApplyVisibility(),
                                            { values: [ALL], serialize: false });
            node.addWidget("button", "🛠 Gérer catégories & CSV", null, () => openManager(), { serialize: false });
            node.addWidget("button", "🔃 Recharger les CSV", null, () => node.fmjRefresh(), { serialize: false });
            node.addWidget("button", "🔄 Reset All", null, () => node.fmjResetAll(), { serialize: false });

            node.fmjRefresh();
            return result;
        };

        // Après chargement d'un workflow : réappliquer les choix sauvegardés
        const looksLikeSelections = (v) => {
            if (typeof v !== "string") return false;
            try { const o = JSON.parse(v); return !!o && typeof o === "object" && !Array.isArray(o); }
            catch (e) { return false; }
        };
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function (info) {
            const result = onConfigure?.apply(this, arguments);
            // Anciens workflows : un champ texte supprimé depuis (l'ancien « compteur ») précédait
            // « selections » ; les valeurs sauvegardées sont donc décalées d'une position : on les rattrape.
            const wv = info?.widgets_values;
            if (Array.isArray(wv) && this.fmjSelections) {
                const pos = (this.widgets || []).filter((w) => w.options?.serialize !== false)
                                                .findIndex((w) => w === this.fmjSelections);
                if (pos >= 0 && !looksLikeSelections(wv[pos]) && looksLikeSelections(wv[pos + 1])) {
                    this.fmjSelections.value = wv[pos + 1];
                }
            }
            this.fmjRefresh();
            return result;
        };

        nodeType.prototype.fmjDynamicWidgets = function () {
            return (this.widgets || []).filter((w) => w.fmjDynamic);
        };

        nodeType.prototype.fmjReadSelections = function () {
            try {
                const obj = JSON.parse(this.fmjSelections?.value || "{}");
                return obj && typeof obj === "object" ? obj : {};
            } catch (e) { return {}; }
        };

        // Reconstruit un menu par CSV à partir de l'arborescence du serveur
        nodeType.prototype.fmjRefresh = async function (knownTree) {
            const token = ++this.fmjToken;
            let tree = knownTree;
            if (!tree) {
                try { tree = await fetchTree(); }
                catch (e) { console.error("FMJ-SP Pro: chargement des CSV impossible", e); return; }
            }
            if (token !== this.fmjToken) return;   // une requête plus récente a pris le relais

            const previous = this.fmjReadSelections();
            for (const w of this.fmjDynamicWidgets()) previous[w.fmjKey] = w.value;

            this.widgets = (this.widgets || []).filter((w) => !w.fmjDynamic);

            const categories = [];
            for (const cat of tree.categories) {
                if (!cat.files.length) continue;
                categories.push(cat.name);
                for (const file of cat.files) {
                    const values = [...MODES, ...(file.lines.length ? file.lines : ["(vide)"])];
                    const value = values.includes(previous[file.key]) ? previous[file.key] : "disabled";
                    const label = cat.virtual ? file.name : `${cat.name} › ${file.name}`;
                    const widget = this.addWidget("combo", label, value, () => this.fmjSync(),
                                                  { values, serialize: false });
                    widget.fmjDynamic = true;
                    widget.fmjKey = file.key;
                    widget.fmjCategory = cat.name;
                }
            }

            if (this.fmjFilter) {
                this.fmjFilter.options.values = [ALL, ...categories];
                if (!this.fmjFilter.options.values.includes(this.fmjFilter.value)) this.fmjFilter.value = ALL;
            }

            this.fmjSync();
            this.fmjApplyVisibility();
        };

        // Écrit les choix courants dans le champ JSON envoyé au backend
        nodeType.prototype.fmjSync = function () {
            if (!this.fmjSelections) return;
            const obj = {};
            for (const w of this.fmjDynamicWidgets()) obj[w.fmjKey] = w.value;
            this.fmjSelections.value = JSON.stringify(obj);
        };

        nodeType.prototype.fmjApplyVisibility = function () {
            const hideDisabled = !!this.fmjToggle?.value;
            const filter = this.fmjFilter?.value ?? ALL;
            let hidden = 0;
            for (const w of this.fmjDynamicWidgets()) {
                // Un menu actif reste toujours visible, même hors du filtre : il contribue au prompt
                const outOfFilter = filter !== ALL && w.fmjCategory !== filter && w.value === "disabled";
                const isDisabled = hideDisabled && w.value === "disabled";
                w.hidden = outOfFilter || isDisabled;
                if (isDisabled && !outOfFilter) hidden++;
            }
            this.fmjHiddenCount = hidden;
            this.setSize([this.size[0], this.computeSize()[1]]);
            this.setDirtyCanvas(true, true);
        };

        nodeType.prototype.fmjResetAll = function () {
            let count = 0;
            for (const w of this.fmjDynamicWidgets()) {
                if (w.value !== "disabled") { w.value = "disabled"; count++; }
            }
            this.fmjSync();
            this.fmjApplyVisibility();
            // Réinitialise aussi les compteurs increment/decrement côté backend
            // (silencieusement ignoré si le serveur est une ancienne version)
            post("/fmj_sp/counters/reset", {}).catch(() => {});
            this.fmjMessage = `✅ ${count} reset!`;
            setTimeout(() => { this.fmjMessage = null; this.setDirtyCanvas(true, true); }, 2000);
        };

        const onDrawForeground = nodeType.prototype.onDrawForeground;
        nodeType.prototype.onDrawForeground = function (ctx) {
            onDrawForeground?.apply(this, arguments);
            ctx.font = "bold 12px Arial";
            if (this.fmjToggle?.value && this.fmjHiddenCount > 0) {
                ctx.fillStyle = "#4CAF50";
                ctx.fillText(`👁 ${this.fmjHiddenCount} masqué(s)`, this.size[0] - 100, -10);
            }
            if (this.fmjMessage) {
                ctx.fillStyle = "#2196F3";
                ctx.fillText(this.fmjMessage, this.size[0] / 2 - 40, 30);
            }
        };
    },
});
