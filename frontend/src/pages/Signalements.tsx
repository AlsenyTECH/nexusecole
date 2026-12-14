import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Megaphone, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Liste, Pastille, Section } from "@/components/design";
import { QR } from "@/components/QR";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { api, messageErreur, post } from "@/lib/api";
import { dateHeure } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";
import { cn } from "@/lib/utils";

type Echange = { id: number; de_l_ecole: boolean; interne: boolean; texte: string; le: string; par_nom: string | null };
type Signalement = {
  id: number | null; categorie: string; categorie_libelle: string; texte: string; lieu: string; personnes: string;
  statut: "nouveau" | "en_cours" | "clos"; statut_libelle: string; cree_le: string; clos_le: string | null; echanges: Echange[];
};
const TONS = { nouveau: "rouge", en_cours: "or", clos: "gris" } as const;

function Fil({ s, equipe }: { s: Signalement; equipe: boolean }) {
  return (
    <div className="space-y-2">
      <div className="rounded-xl bg-muted p-3 text-sm">
        <div className="mb-1 text-xs text-muted-foreground">{equipe ? "Signalement" : "Votre signalement"} · {dateHeure(s.cree_le)}{s.lieu ? ` · ${s.lieu}` : ""}{s.personnes ? ` · ${s.personnes}` : ""}</div>
        <p className="whitespace-pre-line">{s.texte}</p>
      </div>
      {s.echanges.map((e) => (
        <div key={e.id} className={cn("rounded-xl p-3 text-sm", e.interne ? "border border-dashed bg-card" : e.de_l_ecole ? "ml-6 bg-primary-soft" : "mr-6 bg-muted")}>
          <div className="mb-1 text-xs text-muted-foreground">{e.interne ? "Note interne" : e.de_l_ecole ? "L'école" : equipe ? "L'auteur" : "Vous"}{e.par_nom ? ` (${e.par_nom})` : ""} · {dateHeure(e.le)}</div>
          <p className="whitespace-pre-line">{e.texte}</p>
        </div>
      ))}
    </div>
  );
}

/** Page publique, sans connexion : rien n'identifie l'auteur. Il repart avec un code pour suivre la réponse de l'école. */
export function Signaler() {
  const [mode, setMode] = useState<"depot" | "suivi">("depot");
  const { data } = useQuery({ queryKey: ["signalement-public"], queryFn: () => api<{ categories: Record<string, string>; ecole: string }>("/api/signalements") });
  const [f, setF] = useState({ categorie: "", texte: "", lieu: "", personnes: "" });
  const [code, setCode] = useState("");
  const [recu, setRecu] = useState("");
  const [suivi, setSuivi] = useState<Signalement | null>(null);
  const [message, setMessage] = useState("");
  const [envoi, setEnvoi] = useState(false);

  async function deposer(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    try { setRecu((await post<{ code: string }>("/api/signalements", f)).code); } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }
  async function suivre(e: FormEvent, avecMessage = false) {
    e.preventDefault();
    setEnvoi(true);
    try {
      setSuivi(await post<Signalement>("/api/signalements/suivi", { code, ...(avecMessage ? { message } : {}) }));
      if (avecMessage) { setMessage(""); toast.success("Message envoyé à l'école"); }
    } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }

  return (
    <div className="mx-auto min-h-dvh max-w-xl space-y-5 p-4 py-8">
      <div className="space-y-2 text-center">
        <span className="mx-auto grid size-12 place-items-center rounded-2xl bg-primary text-primary-foreground"><ShieldCheck /></span>
        <h1 className="text-2xl font-semibold">Signaler sans donner son nom</h1>
        <p className="text-sm text-muted-foreground">{data?.ecole ? `${data.ecole} · ` : ""}Harcèlement, violence, racket, élève en danger : dis-le ici. Ton nom n'est pas demandé et rien ne permet de te retrouver.</p>
      </div>
      <div className="flex gap-2">
        {([["depot", "Faire un signalement"], ["suivi", "Suivre avec mon code"]] as const).map(([v, l]) => (
          <button key={v} type="button" onClick={() => setMode(v)} className={cn("flex-1 rounded-lg px-3 py-2 text-sm font-medium", mode === v ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground")}>{l}</button>
        ))}
      </div>
      {mode === "depot" ? recu ? (
        <div className="space-y-3 rounded-2xl border border-primary/40 bg-card p-5 text-center shadow-carte">
          <p className="font-semibold">Merci. Ton signalement est bien arrivé.</p>
          <p className="text-sm text-muted-foreground">Note ce code maintenant : il ne sera plus jamais affiché. Il te permettra de lire la réponse de l'école.</p>
          <div className="chiffres select-all rounded-xl bg-muted py-3 text-xl font-bold tracking-widest">{recu}</div>
          <Button variant="secondary" onClick={() => { setCode(recu); setRecu(""); setF({ categorie: "", texte: "", lieu: "", personnes: "" }); setMode("suivi"); }}>J'ai noté mon code</Button>
        </div>
      ) : (
        <form onSubmit={deposer} className="space-y-4 rounded-2xl border border-border/80 bg-card p-5 shadow-carte">
          <Champ label="Que veux-tu signaler ?">
            <Choix required value={f.categorie} onChange={(e) => setF({ ...f, categorie: e.target.value })}>
              <option value="">Choisir…</option>
              {Object.entries(data?.categories ?? {}).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </Choix>
          </Champ>
          <Champ label="Que se passe-t-il ?"><Textarea required minLength={20} rows={5} value={f.texte} onChange={(e) => setF({ ...f, texte: e.target.value })} placeholder="Raconte avec tes mots : quoi, depuis quand, à quelle fréquence." /></Champ>
          <Champ label="Où ? (facultatif)"><Input value={f.lieu} onChange={(e) => setF({ ...f, lieu: e.target.value })} placeholder="Cour, toilettes, car, groupe WhatsApp…" /></Champ>
          <Champ label="Qui est concerné ? (facultatif)"><Input value={f.personnes} onChange={(e) => setF({ ...f, personnes: e.target.value })} placeholder="Une classe, des prénoms…" /></Champ>
          <Button type="submit" className="w-full" disabled={envoi}>Envoyer</Button>
          <p className="text-center text-xs text-muted-foreground">En cas de danger immédiat, préviens tout de suite un adulte de l'école ou appelle le 116 (protection de l'enfance).</p>
        </form>
      ) : (
        <div className="space-y-4 rounded-2xl border border-border/80 bg-card p-5 shadow-carte">
          <form onSubmit={suivre} className="flex gap-2">
            <Input required value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="XXXX-XXXX-XXXX-XXXX" className="chiffres" aria-label="Code de suivi" />
            <Button type="submit" disabled={envoi}>Voir</Button>
          </form>
          {suivi ? (
            <>
              <Pastille ton={TONS[suivi.statut]}>{suivi.statut_libelle}</Pastille>
              <Fil s={suivi} equipe={false} />
              {suivi.statut !== "clos" ? (
                <form onSubmit={(e) => suivre(e, true)} className="space-y-2">
                  <Textarea required rows={3} value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Ajouter une précision ou répondre à l'école" />
                  <Button type="submit" disabled={envoi}>Envoyer</Button>
                </form>
              ) : null}
            </>
          ) : null}
        </div>
      )}
    </div>
  );
}

/** Équipe habilitée : lire, répondre à l'auteur (toujours anonyme), garder des notes internes, clore. */
export function Signalements() {
  const rafraichir = useRafraichir();
  const [ouvert, setOuvert] = useState<number | null>(null);
  const [reponse, setReponse] = useState("");
  const [interne, setInterne] = useState(false);
  const { data } = useQuery({ queryKey: ["signalements"], queryFn: () => api<{ signalements: Signalement[]; nouveaux: number }>("/api/signalements/gestion"), refetchInterval: 60_000 });
  const adresse = `${window.location.origin}/signaler`;

  async function agir(s: Signalement, corps: Record<string, unknown>) {
    try { await post(`/api/signalements/gestion/${s.id}`, corps); rafraichir("signalements"); setReponse(""); } catch (e) { toast.error(messageErreur(e)); }
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Signalements anonymes" sousTitre="Harcèlement, violences, racket : les élèves et les parents écrivent sans donner leur nom." />
      <div className="flex flex-wrap items-center gap-4 rounded-xl border border-border/80 bg-card p-4 shadow-carte">
        <QR texte={adresse} taille={96} />
        <div className="min-w-0 flex-1 space-y-1 text-sm">
          <div className="flex items-center gap-2 font-semibold"><Megaphone className="size-4" /> Faites connaître la page</div>
          <p className="text-muted-foreground">Affichez ce QR code dans les classes et envoyez l'adresse aux parents. Aucun compte n'est nécessaire.</p>
          <a href={adresse} target="_blank" rel="noreferrer" className="break-all font-medium text-primary underline">{adresse}</a>
        </div>
      </div>
      <Section titre="Signalements reçus" action={data?.nouveaux ? <Pastille ton="rouge">{data.nouveaux} nouveau(x)</Pastille> : undefined}>
        {data?.signalements.length ? (
          <Liste>
            {data.signalements.map((s) => (
              <div key={s.id} className="px-4 py-3">
                <button type="button" className="flex w-full flex-wrap items-center gap-3 text-left" onClick={() => { setOuvert(ouvert === s.id ? null : s.id); setReponse(""); }}>
                  <div className="min-w-0 flex-1">
                    <div className="font-medium">{s.categorie_libelle}</div>
                    <div className="truncate text-xs text-muted-foreground">{dateHeure(s.cree_le)} · {s.texte}</div>
                  </div>
                  <Pastille ton={TONS[s.statut]}>{s.statut_libelle}</Pastille>
                </button>
                {ouvert === s.id ? (
                  <div className="mt-3 space-y-3">
                    <Fil s={s} equipe />
                    {s.statut !== "clos" ? (
                      <form onSubmit={(e) => { e.preventDefault(); agir(s, { reponse, interne }); }} className="space-y-2">
                        <Textarea required rows={3} value={reponse} onChange={(e) => setReponse(e.target.value)} placeholder={interne ? "Note pour l'équipe (jamais montrée à l'auteur)" : "Réponse à l'auteur : il la lira avec son code de suivi"} />
                        <div className="flex flex-wrap items-center gap-3">
                          <label className="flex items-center gap-2 text-sm"><Switch checked={interne} onCheckedChange={setInterne} /> Note interne</label>
                          <Button type="submit" size="sm">{interne ? "Ajouter la note" : "Répondre"}</Button>
                          <Button type="button" size="sm" variant="ghost" onClick={() => { if (window.confirm("Clore ce signalement ? L'auteur ne pourra plus y répondre.")) agir(s, { statut: "clos" }); }}>Clore</Button>
                        </div>
                      </form>
                    ) : <Button size="sm" variant="ghost" onClick={() => agir(s, { statut: "en_cours" })}>Rouvrir</Button>}
                  </div>
                ) : null}
              </div>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Aucun signalement pour l'instant.</p>}
      </Section>
    </div>
  );
}
