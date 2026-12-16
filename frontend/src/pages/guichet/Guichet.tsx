// Le guichet : trois zones côte à côte sur ordinateur (qui paie, le compte de l'élève, le reçu en cours),
// l'une sous l'autre sur téléphone, avec le bouton « Encaisser » toujours sous le pouce.
//
// Ce fichier garde l'état (quel élève, quelles échéances cochées, quel montant) et envoie le paiement.
// Les zones qui ne font qu'afficher sont dans zones.tsx.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import { toast } from "sonner";
import { Champ } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, messageErreur, post } from "@/lib/api";
import { aujourdhui, fcfa, pays } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";
import type { Paiement, Situation } from "@/lib/types";
import { cn, ouvrirDocument } from "@/lib/utils";
import { ClotureAveugle, CompteEleve, MaCaisse, QuiPaie, Somme, type DonneesGuichet } from "./zones";

// Dans l'ordre où on les rencontre au guichet. Le porte-monnaie n'existe que si l'école a les cartes.
const MOYENS_GUICHET: [code: string, nom: string][] = [
  ["especes", "Espèces"], ["wave", "Wave"], ["orange_money", "Orange Money"], ["free_money", "Free Money"],
  ["virement", "Virement"], ["cheque", "Chèque"], ["portefeuille", "Porte-monnaie"],
];
const SANS_REFERENCE = ["especes", "portefeuille"];
const BOUTON_ENCAISSER = "rounded-[14px] bg-marque font-bold text-marque-foreground transition-colors hover:bg-marque-clair "
  + "focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/30 disabled:pointer-events-none disabled:opacity-50";

export function Guichet({ carte = false }: { carte?: boolean }) {
  const rafraichir = useRafraichir();
  // L'élève ouvert est dans l'adresse (?inscription=12) : on peut recharger la page ou envoyer le lien à un collègue.
  const [params, setParams] = useSearchParams();
  const inscription = Number(params.get("inscription")) || null;

  const [q, setQ] = useState("");
  const [choisies, setChoisies] = useState<number[]>([]); // échéances cochées
  const [saisi, setSaisi] = useState<string | null>(null); // montant tapé pour un paiement partiel ; null = tout ce qui est coché
  const [moyen, setMoyen] = useState("especes");
  const [reference, setReference] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [recu, setRecu] = useState<Paiement | null>(null);
  const [cloture, setCloture] = useState(false);
  const champRecherche = useRef<HTMLInputElement>(null);
  const zoneCompte = useRef<HTMLElement>(null);
  const boutonImprimer = useRef<HTMLButtonElement>(null);

  const { data: g } = useQuery({ queryKey: ["guichet"], queryFn: () => api<DonneesGuichet>("/api/finances/guichet") });
  const { data: s, error, isPending } = useQuery({
    queryKey: ["situation", inscription],
    enabled: inscription !== null,
    queryFn: () => api<Situation>(`/api/inscriptions/${inscription}/situation`),
  });

  const jour = aujourdhui();
  // À l'ouverture d'un compte, et après chaque paiement (le « déjà payé » change), on propose de régler
  // ce qui est en retard ; sinon la prochaine échéance.
  useEffect(() => {
    if (!s) return;
    const ouvertes = s.echeances.filter((e) => e.reste > 0);
    const echues = ouvertes.filter((e) => e.date_limite < jour);
    setChoisies((echues.length ? echues : ouvertes.slice(0, 1)).map((e) => e.id));
    setSaisi(null);
  }, [s?.inscription, s?.paye]);

  // Paiement enregistré : « Imprimer le reçu » prend le focus (Entrée suffit) et vient à l'écran sur téléphone.
  useEffect(() => {
    if (!recu) return;
    boutonImprimer.current?.focus({ preventScroll: true });
    boutonImprimer.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [recu]);

  function choisir(id: number | null) {
    setRecu(null); setSaisi(null); setReference(""); setMoyen("especes"); setQ("");
    setParams((p) => {
      const suivants = new URLSearchParams(p);
      if (id) suivants.set("inscription", String(id)); else suivants.delete("inscription");
      return suivants;
    }, { replace: true });
    if (id) {
      // Sur téléphone, le compte est sous la recherche : on y descend.
      if (window.matchMedia("(max-width: 767px)").matches) setTimeout(() => zoneCompte.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    } else {
      champRecherche.current?.focus();
    }
  }
  function basculer(id: number) {
    setChoisies((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
    setSaisi(null);
  }

  const ouvertes = s?.echeances.filter((e) => e.reste > 0) ?? [];
  const cochees = ouvertes.filter((e) => choisies.includes(e.id));
  const totalCoche = cochees.reduce((t, e) => t + e.reste, 0);
  const montant = saisi === null ? totalCoche : Number(saisi.replace(/\D/g, "")) || 0;
  const depasse = montant > totalCoche;
  const avecReference = !SANS_REFERENCE.includes(moyen);
  const pret = !!s && !recu && cochees.length > 0 && montant > 0 && !depasse;

  async function encaisser(e: FormEvent) {
    e.preventDefault();
    if (!inscription || !pret || envoi) return;
    setEnvoi(true);
    try {
      const p = await post<Paiement>("/api/paiements", {
        inscription, montant, moyen, reference: avecReference ? reference.trim() : "", echeances: cochees.map((x) => x.id),
      });
      setRecu(p);
      setReference("");
      toast.success(`Paiement enregistré, reçu ${p.numero_recu}`);
      rafraichir("situation", "paiements", "tableau-de-bord", "impayes", "caisse", "guichet");
    } catch (err) {
      toast.error(messageErreur(err));
    } finally {
      setEnvoi(false);
    }
  }

  const prenom = s?.nom.split(" ")[0] ?? "";
  return (
    <div className="@container">
      <div className="grid items-start gap-5 @min-[640px]:grid-cols-[minmax(0,1fr)_320px] @min-[1000px]:grid-cols-[270px_minmax(0,1fr)_320px]">
        {/* Deux zones dans une colonne sur écran moyen ; sur grand écran ce conteneur s'efface et chacune prend sa colonne. */}
        <div className="flex min-w-0 flex-col gap-5 @min-[1000px]:contents">
          <QuiPaie q={q} setQ={setQ} champ={champRecherche} file={g?.file} choisi={inscription} choisir={choisir} carte={carte} />
          {/* key : un autre élève = une zone remise à neuf (liste des échéances repliée) */}
          <CompteEleve key={inscription ?? 0} s={s} attente={inscription !== null && isPending} erreur={inscription !== null ? error : null} jour={jour}
            choisies={choisies} basculer={basculer} fermer={() => choisir(null)} ancre={zoneCompte} />
        </div>

        <div className="flex min-w-0 flex-col gap-4 @min-[640px]:[@media(min-height:940px)]:sticky @min-[640px]:[@media(min-height:940px)]:top-6">
          <section aria-label="Reçu en cours"
            className={cn("flex-col gap-3.5 rounded-xl border border-border bg-card p-4 md:p-[22px]", s || recu ? "flex" : "hidden @min-[640px]:flex")}>
            <h2 className="text-lg font-bold md:text-xl">Reçu en cours</h2>
            {recu ? (
              <div className="flex flex-col gap-3">
                <p role="status" className="rounded-xl bg-ok-soft px-3.5 py-3 font-bold text-ok">
                  Paiement enregistré, reçu n° <span className="whitespace-nowrap">{recu.numero_recu}</span> : {fcfa(recu.montant)}.
                </p>
                {g?.recu_aux_familles ? <p className="text-sm text-muted-foreground">Si la famille a un numéro enregistré, elle reçoit aussi le reçu par message.</p> : null}
                <Button ref={boutonImprimer} size="lg" onClick={() => ouvrirDocument(`/recus/${recu.id}`)}><Printer /> Imprimer le reçu</Button>
                <Button variant="secondary" size="lg" onClick={() => choisir(null)}>Élève suivant</Button>
                {ouvertes.length ? (
                  <button type="button" onClick={() => setRecu(null)} className="self-start text-sm font-medium text-accent-foreground underline underline-offset-2 hover:no-underline">
                    Encaisser autre chose pour {prenom}
                  </button>
                ) : null}
              </div>
            ) : !s ? (
              <p className="text-muted-foreground">Il se remplit dès que vous ouvrez le compte d'un élève.</p>
            ) : !ouvertes.length ? (
              <p className="text-muted-foreground">Rien à encaisser : toutes les échéances de {prenom} sont soldées.</p>
            ) : (
              <form id="guichet-recu" onSubmit={encaisser} className="flex flex-col gap-3.5">
                {cochees.length ? (
                  <ul className="flex flex-col gap-1.5 border-b border-dashed border-border pb-3">
                    {(cochees.length > 4 ? cochees.slice(0, 3) : cochees).map((e) => (
                      <li key={e.id} className="flex items-baseline justify-between gap-3">
                        <span className="min-w-0">{e.libelle}</span>
                        <span className="whitespace-nowrap">{fcfa(e.reste)}</span>
                      </li>
                    ))}
                    {cochees.length > 4 ? (
                      <li className="flex items-baseline justify-between gap-3 text-muted-foreground">
                        <span className="min-w-0">et {cochees.length - 3} autres échéances</span>
                        <span className="whitespace-nowrap">{fcfa(cochees.slice(3).reduce((t, e) => t + e.reste, 0))}</span>
                      </li>
                    ) : null}
                  </ul>
                ) : <p className="rounded-xl bg-muted px-3.5 py-3 text-sm text-muted-foreground">Cochez au moins une échéance dans le compte de l'élève.</p>}

                {/* Sur téléphone, le total est dans la barre du bas, à côté du bouton. */}
                <div className="hidden md:block">
                  <div className="text-sm text-muted-foreground">À encaisser</div>
                  <output className="block font-heading text-[38px] font-bold leading-[1.1]"><Somme n={montant} /></output>
                </div>

                {cochees.length ? (
                  saisi === null ? (
                    <button type="button" onClick={() => setSaisi(String(totalCoche))}
                      className="self-start text-sm font-medium text-accent-foreground underline underline-offset-2 hover:no-underline">
                      La famille verse une partie seulement
                    </button>
                  ) : (
                    <Champ label={`Montant versé (${pays.devise})`}
                      aide={depasse ? <span className="font-medium text-danger">Le montant dépasse les échéances cochées ({fcfa(totalCoche)}). Cochez-en une de plus.</span>
                        : montant > 0 && montant < totalCoche ? `Il restera ${fcfa(totalCoche - montant)} sur les échéances cochées.` : undefined}>
                      <div className="flex gap-2">
                        <Input autoFocus inputMode="numeric" value={saisi} onChange={(e) => setSaisi(e.target.value)} aria-invalid={depasse}
                          className="h-12 text-lg font-bold sm:text-lg" />
                        <Button type="button" variant="secondary" className="h-12 shrink-0" onClick={() => setSaisi(null)}>Tout régler</Button>
                      </div>
                    </Champ>
                  )
                ) : null}

                <div role="group" aria-label="Moyen de paiement" className="grid grid-cols-3 gap-2">
                  {MOYENS_GUICHET.filter(([code]) => carte || code !== "portefeuille").map(([code, nom]) => (
                    <button type="button" key={code} aria-pressed={moyen === code} onClick={() => setMoyen(code)}
                      className={cn("min-h-12 rounded-xl border-2 px-1 py-1.5 text-sm font-bold leading-tight transition-colors", code === "portefeuille" && "col-span-full",
                        "focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/30",
                        moyen === code ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card hover:bg-muted")}>
                      {nom}
                    </button>
                  ))}
                </div>
                {avecReference ? (
                  <Champ label="Référence de la transaction" aide="Elle figure sur le reçu et sert au rapprochement.">
                    <Input required value={reference} onChange={(e) => setReference(e.target.value)} autoComplete="off"
                      placeholder={moyen === "wave" ? "ex. T_ABC123" : moyen === "cheque" ? "n° du chèque" : "n° de transaction"} />
                  </Champ>
                ) : moyen === "portefeuille" ? (
                  <p className="text-sm text-muted-foreground">Le montant est débité du porte-monnaie de la carte de l'élève.</p>
                ) : null}

                <button type="submit" disabled={!pret || envoi} className={cn(BOUTON_ENCAISSER, "hidden min-h-14 px-4 text-[17px] md:block")}>
                  {envoi ? "Enregistrement…" : pret ? `Encaisser ${fcfa(montant)}` : "Encaisser"}
                </button>
              </form>
            )}
          </section>
          <MaCaisse c={g?.ma_caisse} cloturer={() => setCloture(true)} />
        </div>
      </div>

      {/* Téléphone : le total et le bouton restent collés au-dessus de la barre d'onglets pendant qu'on coche. */}
      {s && !recu && ouvertes.length ? (
        <div className="sticky bottom-[calc(69px+env(safe-area-inset-bottom))] z-20 -mx-4 mt-5 flex items-center gap-3 border-t border-border bg-card px-4 py-2.5 shadow-haute md:hidden">
          <div className="min-w-0 flex-1">
            <div className="text-[13px] text-muted-foreground">À encaisser</div>
            <div className="font-heading text-[22px] font-bold leading-tight"><Somme n={montant} /></div>
          </div>
          <button type="submit" form="guichet-recu" disabled={!pret || envoi} className={cn(BOUTON_ENCAISSER, "min-h-12 px-6 text-base")}>
            {envoi ? "Enregistrement…" : "Encaisser"}
          </button>
        </div>
      ) : null}

      <ClotureAveugle ouvert={cloture} fermer={() => setCloture(false)} />
    </div>
  );
}
