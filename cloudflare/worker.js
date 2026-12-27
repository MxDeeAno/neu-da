// Neu da: laesst den Telegram-Bot sofort antworten und startet die Suche puenktlich.
// Laeuft bei Cloudflare. Geheime Werte stehen NICHT hier, sondern unter
// Settings > Variables and Secrets: TELEGRAM_TOKEN, TELEGRAM_CHAT, GITHUB_TOKEN
const REPO = "MxDeeAno/neu-da";
const SEITE = "https://mxdeeano.github.io/neu-da/";
const HILFE = `Das kann ich:

/seite: Deine Seite öffnen
/songs: Die neuesten Songs anzeigen
/liste: Deine Künstler und Uhrzeiten anzeigen
/neu: Künstler hinzufügen, z. B. /neu Pashanim
/weg: Künstler entfernen, z. B. /weg Pashanim
/zeit: Uhrzeit hinzufügen, z. B. /zeit 14:30
/zeitweg: Uhrzeit entfernen, z. B. /zeitweg 14:30
/pruefen: Jetzt sofort nach neuen Songs suchen
/help: Alle Befehle anzeigen

Kommen Songs vom falschen Künstler? Entferne ihn und schick /neu mit dem Link zu seiner Seite bei Apple Music.`;

const wert = (env, k) => (env[k] || "").trim();
const zahl = n => String(n || 0).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const klein = s => s.toLocaleLowerCase("de");

async function telegram(env, methode, daten) {
  const r = await fetch(`https://api.telegram.org/bot${wert(env, "TELEGRAM_TOKEN")}/${methode}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(daten) });
  const d = await r.json().catch(() => ({}));
  if (!d.ok) throw new Error(`Telegram ${methode}: ${d.description || r.status}`);
  return d.result;
}
const sage = (env, text, mehr = {}) => telegram(env, "sendMessage", {
  chat_id: wert(env, "TELEGRAM_CHAT"), text: text.slice(0, 4000),
  link_preview_options: { is_disabled: true }, ...mehr });

function github(env, pfad, opt = {}) {
  return fetch(`https://api.github.com/repos/${REPO}/${pfad}`, { ...opt, headers: {
    Authorization: `Bearer ${wert(env, "GITHUB_TOKEN")}`, "User-Agent": "neu-da-bot",
    Accept: "application/vnd.github+json", ...opt.headers } });
}
async function lies(env, datei) {
  const r = await github(env, `contents/${datei}`, { headers: { Accept: "application/vnd.github.raw+json" } });
  if (!r.ok) throw new Error(`GitHub lesen ${r.status}`);
  return r.json();
}
// Liest die Datei, laesst sie aendern und speichert sie. aendern() gibt null zurueck, wenn nichts zu tun ist.
async function aendere(env, datei, aendern) {
  for (let i = 0; i < 4; i++) {
    const r = await github(env, `contents/${datei}`);
    if (!r.ok) throw new Error(`GitHub lesen ${r.status}`);
    const d = await r.json();
    const alt = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(d.content.replace(/\s/g, "")), c => c.charCodeAt(0))));
    const neu = aendern(alt);
    if (!neu) return false;
    let bin = "";
    for (const b of new TextEncoder().encode(JSON.stringify(neu, null, 1) + "\n")) bin += String.fromCharCode(b);
    const w = await github(env, `contents/${datei}`, { method: "PUT",
      body: JSON.stringify({ message: "Über Telegram geändert", content: btoa(bin), sha: d.sha }) });
    if (w.ok) return true;
    if (w.status !== 409) throw new Error(`GitHub speichern ${w.status}`);
  }
  throw new Error("GitHub speichern 409");
}
async function suche(env) {
  const r = await github(env, "actions/workflows/check.yml/dispatches", { method: "POST",
    body: JSON.stringify({ ref: "main", inputs: { test_push: "false" } }) });
  if (!r.ok) throw new Error(`GitHub starten ${r.status}`);
}
async function deezer(pfad) {
  const d = await (await fetch(`https://api.deezer.com/${pfad}`)).json();
  if (d.error && d.error.code !== 800) throw new Error("Deezer");
  return d;
}

async function neu(env, arg) {
  if (!arg) return sage(env, "Schreib den Namen dazu, zum Beispiel: /neu Pashanim");
  const m = arg.match(/deezer\.com\/(?:\w+\/)?artist\/(\d{1,15})/) || arg.match(/^id:(\d{1,15})$/);
  const ap = arg.match(/music\.apple\.com\/\S*artist\/(?:[^\/\s]+\/)?(\d{1,15})/);
  let a, andere = [];
  if (ap) {
    const r = await (await fetch(`https://itunes.apple.com/lookup?id=${ap[1]}&country=DE`)).json();
    if (r.results?.[0]?.wrapperType !== "artist") return sage(env, "Diesen Künstler gibt es bei Apple Music nicht.");
    a = { id: r.results[0].artistId, name: r.results[0].artistName, quelle: "apple" };
  } else if (m) {
    a = await deezer(`artist/${m[1]}`);
    if (a.error) return sage(env, "Diesen Künstler gibt es bei Deezer nicht.");
  } else {
    const treffer = (await deezer(`search/artist?limit=25&q=${encodeURIComponent(arg)}`)).data || [];
    const genau = treffer.filter(t => klein(t.name) === klein(arg)).sort((x, y) => (y.nb_fan || 0) - (x.nb_fan || 0));
    if (!treffer.length) return sage(env, `Zu „${arg}“ habe ich niemanden gefunden.`);
    if (!genau.length) return sage(env, `„${arg}“ gibt es nicht genau so. Meinst du:\n\n` +
      treffer.slice(0, 5).map(t => `${t.name} (${zahl(t.nb_fan)} Fans)\n/neu_${t.id}`).join("\n"));
    a = genau[0]; andere = genau.slice(1, 4);
  }
  const ok = await aendere(env, "kuenstler.json", l => l.some(k => k.id === a.id) ? null : [...l, a.quelle ? { id: a.id, name: a.name, quelle: a.quelle } : { id: a.id, name: a.name }]);
  if (!ok) return sage(env, `${a.name} ist schon auf deiner Liste.`);
  let text = `${a.name} ist jetzt dabei (${a.quelle ? "Apple Music" : zahl(a.nb_fan) + " Fans"}).\nFalsch? /weg_${a.id}`;
  if (andere.length) text += "\n\nAndere mit dem Namen:\n" + andere.map(t => `${zahl(t.nb_fan)} Fans: /neu_${t.id}`).join("\n");
  if (a.quelle) await sage(env, text);
  else try {
    await telegram(env, "sendPhoto", { chat_id: wert(env, "TELEGRAM_CHAT"), photo: a.picture_medium, caption: text });
  } catch { await sage(env, text); }
  await suche(env);
}

async function weg(env, arg) {
  let raus;
  const ok = arg && await aendere(env, "kuenstler.json", l => {
    raus = l.filter(k => `id:${k.id}` === arg || klein(k.name) === klein(arg));
    return raus.length ? l.filter(k => !raus.includes(k)) : null;
  });
  if (!ok) return sage(env, "Den habe ich nicht auf deiner Liste. Mit /liste siehst du alle.");
  await sage(env, `${raus[0].name} ist entfernt.\nDoch behalten? ${raus[0].quelle ? `/neu https://music.apple.com/de/artist/${raus[0].id}` : `/neu_${raus[0].id}`}`);
  await suche(env);
}

async function zeit(env, wort, arg) {
  const m = klein(arg).match(/^(\d{1,2})[:.](\d{2})(?: ?uhr)?$/);
  if (!m || +m[1] > 23 || +m[2] > 59) return sage(env, `Schreib die Uhrzeit so dazu: ${wort} 14:30`);
  const z = `${m[1].padStart(2, "0")}:${m[2]}`;
  let liste, grund = "";
  await aendere(env, "zeiten.json", l => {
    liste = l;
    if (wort === "/zeit") {
      if (l.includes(z)) { grund = `${z} ist schon eingestellt.\n`; return null; }
      if (l.length >= 24) { grund = "Mehr als 24 Uhrzeiten gehen nicht.\n"; return null; }
      return liste = [...l, z].sort();
    }
    if (!l.includes(z)) { grund = `${z} ist nicht eingestellt.\n`; return null; }
    if (l.length === 1) { grund = "Das ist deine letzte Uhrzeit, füge erst eine andere hinzu.\n"; return null; }
    return liste = l.filter(x => x !== z);
  });
  return sage(env, `${grund}Geprüft wird um: ${liste.join(", ")}`);
}

async function befehl(env, text) {
  let [wort, ...rest] = text.trim().split(/\s+/);
  let arg = rest.join(" ").slice(0, 200);
  wort = klein(wort).split("@")[0];
  const m = wort.match(/^\/(neu|weg)_(\d{1,15})$/);
  if (m) { wort = "/" + m[1]; arg = "id:" + m[2]; }
  switch (wort) {
    case "/seite": return sage(env, `Hier ist deine Seite:\n${SEITE}`,
      { reply_markup: { inline_keyboard: [[{ text: "Seite öffnen", url: SEITE }]] } });
    case "/songs": {
      const r = (await lies(env, "releases.json")).releases.slice(0, 10);
      return sage(env, r.length ? "Die neuesten Songs:\n\n" + r.map(x =>
        `${x.datum.slice(8)}.${x.datum.slice(5, 7)}. ${x.kuenstler.join(", ")}: ${x.titel}`).join("\n") : "Noch keine Songs gefunden.");
    }
    case "/liste": {
      const [k, z] = await Promise.all([lies(env, "kuenstler.json"), lies(env, "zeiten.json")]);
      return sage(env, "Deine Künstler:\n" + k.map(x => `${x.name}  /weg_${x.id}`).join("\n") + "\n\nGeprüft wird um: " + z.join(", "));
    }
    case "/neu": return neu(env, arg);
    case "/weg": return weg(env, arg);
    case "/zeit": case "/zeitweg": return zeit(env, wort, arg);
    case "/pruefen":
      await suche(env);
      return sage(env, "Ich suche jetzt. Gibt es etwas Neues, bekommst du in etwa einer Minute eine Nachricht. Sonst bleibt es still.");
    default: return sage(env, HILFE);
  }
}

// Kennwort, mit dem sich Telegram ausweist. Wird aus dem Token berechnet.
async function kennwort(env) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("neu-da:" + wert(env, "TELEGRAM_TOKEN")));
  return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, "0")).join("");
}

async function einrichten(env, url) {
  const z = [];
  const fehlt = ["TELEGRAM_TOKEN", "TELEGRAM_CHAT", "GITHUB_TOKEN"].filter(k => !wert(env, k));
  if (fehlt.length) return ["Es fehlt noch: " + fehlt.join(", "), "Trag es unter Settings > Variables and Secrets ein und lade diese Seite neu."];
  try { await lies(env, "zeiten.json"); z.push("GitHub: ok"); }
  catch (e) { z.push(`GitHub: Fehler (${e.message}). Stimmt der Schlüssel GITHUB_TOKEN?`); }
  try {
    const ziel = url.origin + "/";
    if ((await telegram(env, "getWebhookInfo", {})).url !== ziel)
      await telegram(env, "setWebhook", { url: ziel, secret_token: await kennwort(env), allowed_updates: ["message"], max_connections: 1 });
    z.push("Telegram: ok");
  } catch { z.push("Telegram: Fehler. Stimmt TELEGRAM_TOKEN?"); }
  if (z.every(x => x.endsWith("ok"))) z.push("", "Alles verbunden. Schreib deinem Bot jetzt /help.");
  return z;
}

export default {
  async fetch(req, env) {
    if (req.method !== "POST") {
      const url = new URL(req.url);
      if (url.pathname !== "/") return new Response("", { status: 404 });
      return new Response((await einrichten(env, url)).join("\n"), { headers: { "Content-Type": "text/plain; charset=utf-8" } });
    }
    if (!wert(env, "TELEGRAM_TOKEN") || req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== await kennwort(env))
      return new Response("", { status: 403 });
    const n = (await req.json().catch(() => ({}))).message;
    // Nur der Besitzer darf etwas steuern
    if (n?.text && String(n.chat?.id) === wert(env, "TELEGRAM_CHAT")) {
      try { await befehl(env, n.text); }
      catch (e) {
        console.error(e.message);
        const github = /^GitHub/.test(e.message);
        await sage(env, github ? `Das hat nicht geklappt (${e.message}). Bei 401 oder 403 ist der GitHub-Schlüssel abgelaufen oder darf zu wenig.`
          : "Das hat gerade nicht geklappt. Probier es bitte noch mal.").catch(() => {});
      }
    }
    return new Response("ok");
  },
  // Laeuft jede Minute und startet die Suche genau zu den eingestellten Uhrzeiten
  async scheduled(ev, env) {
    const jetzt = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(ev.scheduledTime));
    if ((await lies(env, "zeiten.json")).includes(jetzt)) await suche(env);
  },
};
