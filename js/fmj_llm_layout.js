// ComfyUI_FMJ_SP/js/fmj_llm_layout.js
// Range les réglages des nœuds LLM par groupes, avec un titre par groupe.
// Seul l'affichage change : l'enregistrement garde l'ordre d'origine des réglages.
import { app } from "../../scripts/app.js";

const NODES = ["FMJ_LLMStudio", "FMJ_LlamaCppChat"];
const GROUPS = [
    ["📝 Prompt", ["category", "template", "prompt", "system_prompt"]],
    ["🧠 Modèle et serveur", ["server_url", "model", "auto_start_server", "server_profile",
        "start_timeout", "timeout", "unload_previous", "unload_after"]],
    ["⚙️ Génération", ["max_tokens", "temperature", "seed", "control_after_generate", "disable_reasoning"]],
    ["🎲 Échantillonnage et répétitions", ["top_p", "top_k", "repeat_penalty", "dry_multiplier",
        "detect_repetition"]],
    ["📐 Format de l'image à générer", ["width", "height", "size_template", "size_position"]],
    ["🖼️ Images en entrée", ["prompt_priority", "image_max_side", "max_images", "label_images",
        "auto_shrink_images"]],
];
const HEADER = "fmj_header";

function header(title) {
    return {
        type: HEADER, name: `${HEADER} ${title}`, value: "",
        serialize: false, options: { serialize: false },
        computeSize: (width) => [width, 22],
        draw(ctx, node, width, y) {
            ctx.save();
            ctx.fillStyle = "#8fd19e";
            ctx.font = "bold 12px sans-serif";
            ctx.textAlign = "left";
            ctx.textBaseline = "middle";
            ctx.fillText(title, 14, y + 13);
            ctx.strokeStyle = "#8fd19e55";
            ctx.beginPath();
            ctx.moveTo(22 + ctx.measureText(title).width, y + 13);
            ctx.lineTo(width - 14, y + 13);
            ctx.stroke();
            ctx.restore();
        },
    };
}

// Modifie le tableau sur place (l'interface garde la même référence)
const replace = (array, items) => array.splice(0, array.length, ...items);

// Ordre d'origine, sans les titres (les réglages ajoutés ensuite restent à la fin)
function canonical(node) {
    const rank = (w) => { const i = node.fmjOrder.indexOf(w.name); return i < 0 ? 1e6 : i; };
    return node.widgets.filter((w) => w.type !== HEADER).sort((a, b) => rank(a) - rank(b));
}

function layout(node) {
    const rest = canonical(node);
    const out = [];
    for (const [title, names] of GROUPS) {
        const found = names.map((n) => rest.find((w) => w.name === n)).filter(Boolean);
        if (!found.length) continue;
        const head = node.fmjHeaders[title] ??= header(title);
        head.advanced = found.every((w) => w.advanced || w.options?.advanced);
        head.options.advanced = head.advanced;
        out.push(head, ...found);
    }
    replace(node.widgets, [...out, ...rest.filter((w) => !out.includes(w))]);
}

app.registerExtension({
    name: "FMJ.LLMLayout",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!NODES.includes(nodeData.name)) return;
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function (...args) {
            const result = created?.apply(this, args);
            this.fmjOrder = (this.widgets ?? []).map((w) => w.name);
            this.fmjHeaders = {};
            if (this.widgets) layout(this);
            return result;
        };
        // Enregistrement et chargement se font dans l'ordre d'origine
        for (const method of ["serialize", "configure"]) {
            const original = nodeType.prototype[method];
            nodeType.prototype[method] = function (...args) {
                if (!this.fmjOrder || !this.widgets) return original.apply(this, args);
                replace(this.widgets, canonical(this));
                try {
                    return original.apply(this, args);
                } finally {
                    layout(this);
                }
            };
        }
    },
});
