// Lead detail side panel, shared by the map and the leads table.
// Usage: LeadDetail.open(lead, { onUpdate(updated), onClose(), onPlace(lead) })

const LeadDetail = (() => {
  let current = null, opts = {};
  const panel = () => $("detail");

  function researchLinks(p) {
    const g = (q) => `https://www.google.com/search?q=${encodeURIComponent(q)}`;
    const place = [p.city, p.state].filter(Boolean).join(", ");
    const name = title(p);
    const links = [
      ["Google Maps (reviews, photos, phone)", `https://www.google.com/maps/search/${encodeURIComponent(`${name} ${p.address || place}`)}`],
      ["Search for the owner", g(`"${name}" ${place} owner`)],
    ];
    if (p.county && p.state) links.push([`${p.county} County property records`, g(`${p.county} County ${p.state} property appraiser parcel search`)]);
    if (p.state) links.push([`${p.state} business filings (LLC lookup)`, `https://opencorporates.com/companies/us_${p.state.toLowerCase()}?q=${encodeURIComponent(name)}`]);
    if (p.extra?.website) links.push(["Park website", p.extra.website.startsWith("http") ? p.extra.website : `https://${p.extra.website}`]);
    return links.map(([label, href]) => el("a", { href, textContent: label, target: "_blank", rel: "noopener" }));
  }

  async function send(promise, msg) {
    const saved = panel().querySelector(".d-saved");
    try {
      const updated = await promise;
      current = updated;
      opts.onUpdate?.(updated);
      render();
      panel().querySelector(".d-saved").textContent = `${msg} · ${new Date().toLocaleTimeString()}`;
    } catch (e) {
      saved.textContent = `Failed: ${e.message}`;
    }
  }
  const patch = (body, msg = "Saved") => send(api(`/api/leads/${current.id}`, jsonBody("PATCH", body)), msg);
  const logCall = (outcome) => send(api(`/api/leads/${current.id}/calls`, jsonBody("POST", {
    outcome, note: panel().querySelector(".d-callnote").value || null,
  })), `Logged: ${OUTCOME_LABELS[outcome]}`);

  async function loadHistory() {
    const list = panel().querySelector(".d-history");
    const id = current.id;
    const acts = await api(`/api/leads/${id}/activity`).catch(() => []);
    if (!current || current.id !== id) return;
    list.replaceChildren(...(acts.length ? acts.map((a) => el("li", {},
      el("span", { textContent: describeActivity(a) }),
      a.note && a.kind === "call" ? el("div", { className: "muted small", textContent: a.note }) : null,
      el("span", { className: "muted small when", textContent: fmtAgo(a.at) }))) :
      [el("li", { className: "muted small", textContent: "No activity yet." })]));
  }

  function render() {
    const p = current;
    const fields = [
      ["Owner", p.owner_name], ["Company", p.company],
      ["Phone", p.phone ? el("a", { href: `tel:${p.phone}`, textContent: p.phone_display }) : null],
      ["Email", p.email ? el("a", { href: `mailto:${p.email}`, textContent: p.email }) : null],
      ["County", p.county], ["Size", p.size],
      ...Object.entries(p.extra || {}).filter(([k]) => k !== "website"),
      ["Calls", p.call_count ? `${p.call_count} · last ${fmtAgo(p.last_contacted_at)}` : "none yet"],
      ["Source", p.source],
    ];
    const callable = p.phone && !p.dnc;
    const outcomeBtns = Object.entries(OUTCOME_LABELS).map(([k, label]) =>
      el("button", { className: "btn small", textContent: label, onclick: () => logCall(k) }));
    const fu = el("input", { type: "date", className: "d-fu", value: p.follow_up_on || "" });
    fu.onchange = () => patch(fu.value ? { follow_up_on: fu.value } : { clear_follow_up: true }, "Follow-up set");
    const quick = [["Tomorrow", 1], ["3 days", 3], ["1 week", 7], ["1 month", 30]].map(([l, n]) =>
      el("button", { className: "btn small ghost", textContent: l, onclick: () => patch({ follow_up_on: addDaysISO(n) }, "Follow-up set") }));
    const statusSel = el("select", {}, ...LEAD_STATUSES.map((s) => el("option", { value: s, textContent: s })));
    statusSel.value = p.status;
    statusSel.onchange = () => patch({ status: statusSel.value }, "Status saved");
    const dnc = el("input", { type: "checkbox", checked: p.dnc });
    dnc.onchange = () => patch({ dnc: dnc.checked });
    const notes = el("textarea", { rows: 4, value: p.notes, placeholder: "Asking price, unit count, owner name, best time to call..." });
    const overdue = p.follow_up_on && p.follow_up_on <= todayISO();

    panel().replaceChildren(
      el("button", { className: "close", textContent: "×", "aria-label": "Close", onclick: close }),
      el("h2", { textContent: title(p) }),
      el("div", { className: "muted" }, statusChip(p.status), " ", p.address || "No address"),
      el("a", { className: "btn primary" + (callable ? "" : " disabled"), href: callable ? `tel:${p.phone}` : "#",
        textContent: p.dnc ? "On Do Not Call list" : p.phone ? `Call ${p.phone_display}` : "No phone listed" }),
      el("section", { className: "box" },
        el("div", { className: "box-title", textContent: "Log a call" }),
        el("input", { className: "d-callnote", placeholder: "Optional note about this call" }),
        el("div", { className: "btn-grid" }, ...outcomeBtns)),
      el("section", { className: "box" + (overdue ? " overdue" : "") },
        el("div", { className: "box-title", textContent: overdue ? "Follow-up due" : "Follow-up" }),
        el("div", { className: "row" }, fu, el("button", { className: "btn small ghost", textContent: "Clear",
          onclick: () => patch({ clear_follow_up: true }, "Follow-up cleared") })),
        el("div", { className: "row wrap" }, ...quick)),
      el("label", {}, "Status", statusSel),
      el("label", { className: "check" }, dnc, " On Do Not Call list"),
      el("label", {}, "Notes", notes),
      el("div", { className: "row" },
        el("button", { className: "btn", textContent: "Save notes", onclick: () => patch({ notes: notes.value }, "Notes saved") }),
        opts.onPlace ? el("button", { className: "btn ghost", textContent: p.lat == null ? "Place on map" : "Move pin",
          onclick: () => opts.onPlace(current) }) : null),
      el("div", { className: "d-saved muted small" }),
      el("dl", {}, ...fields.filter(([, v]) => v).flatMap(([k, v]) =>
        [el("dt", { textContent: k.replace(/_/g, " ") }), el("dd", {}, v)])),
      el("section", { className: "box" },
        el("div", { className: "box-title", textContent: "Find the owner" }),
        el("div", { className: "research" }, ...researchLinks(p))),
      el("section", {},
        el("div", { className: "box-title", textContent: "History" }),
        el("ul", { className: "d-history" })),
      el("p", { className: "muted small", textContent: "Check federal and state Do Not Call rules before you dial." }),
    );
    loadHistory();
  }

  function open(lead, options = {}) {
    current = lead;
    opts = options;
    panel().hidden = false;
    render();
  }
  function close() {
    panel().hidden = true;
    current = null;
    opts.onClose?.();
  }
  return { open, close, get current() { return current; } };
})();

const LEAD_STATUSES = ["new", "contacted", "interested", "dead"];
