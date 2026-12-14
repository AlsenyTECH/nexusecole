import { Fragment, useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Banknote, Ban, CalendarRange, HeartPulse, Pencil, ReceiptText } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Champ, Choix, Indicateur, Liste, Pastille, Section } from "@/components/design";
import { Encaissement } from "@/components/Encaissement";
import { CartePorteMonnaie, ServicesEleve } from "@/components/CarteEleve";
import { ResponsablesEleve } from "@/components/Responsables";
import { CertificatsEleve } from "@/components/Certificats";
import { AlerteSante, DisciplineEleve, SanteEleve, SortiesEleve } from "@/components/VieScolaire";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ouvrirDocument } from "@/lib/utils";
import { api, messageErreur, patch, post, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { date, dateHeure, fcfa, MOYENS } from "@/lib/format";
import { useAnneeActive, useClasses, useRafraichir } from "@/lib/requetes";
import type { Config, Eleve, Inscription, Paiement, Situation } from "@/lib/types";

export function EleveDetail() {
  const { id } = useParams();
  const { peut } = useAuth();
  const { annee } = useAnneeActive();
  const { data: eleve } = useQuery({ queryKey: ["eleves", id], queryFn: () => api<Eleve>(`/api/eleves/${id}`) });
  const { data: inscriptions } = useQuery({
    queryKey: ["inscriptions", "eleve", id],
    queryFn: async () => (await api<Page<Inscription>>(`/api/inscriptions?eleve=${id}`)).results,
  });
  const courante = inscriptions?.find((i) => i.annee === annee?.id) ?? inscriptions?.[0];
  const [encaisser, setEncaisser] = useState(false);
  const [edition, setEdition] = useState(false);
  const { data: config } = useQuery({ queryKey: ["config"], queryFn: () => api<Config>("/api/ecole/config") });

  if (!eleve) return <p className="text-muted-foreground">Chargement…</p>;
  return (
    <div className="space-y-7">
      <Link to="/eleves" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Élèves</Link>
      <div className="flex flex-wrap items-center gap-4">
        <Avatar prenom={eleve.prenom} nom={eleve.nom} taille="lg" />
        <div className="flex-1">
          <h1 className="text-2xl font-semibold md:text-[28px]">{eleve.prenom} {eleve.nom}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <span>{eleve.matricule}</span>
            {eleve.ien ? <span>· IEN {eleve.ien}</span> : config?.pays === "SN" ? <Pastille ton="or">IEN à renseigner</Pastille> : null}
            {eleve.date_naissance ? <span>· né{eleve.sexe === "F" ? "e" : ""} le {date(eleve.date_naissance)}</span> : null}
            {eleve.lieu_naissance ? <span>à {eleve.lieu_naissance}</span> : null}
            {eleve.telephone_contact ? <span>· contact : {eleve.telephone_contact}</span> : null}
          </div>
        </div>
        {peut("eleves.gerer") ? <Button variant="secondary" onClick={() => setEdition(true)}><Pencil /> Modifier la fiche</Button> : null}
        {courante && peut("frais.encaisser") ? <Button onClick={() => setEncaisser(true)}><Banknote /> Encaisser</Button> : null}
      </div>
      <FicheEleve eleve={eleve} />

      {courante ? (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border/80 bg-card p-4 shadow-carte">
          <span className="text-sm text-muted-foreground">Inscrit en</span>
          <Pastille ton="bleu">{courante.classe_nom}</Pastille>
          <span className="text-sm text-muted-foreground">depuis le {date(courante.date_inscription)}</span>
          {courante.reduction_pct ? <Pastille ton="or">Réduction {courante.reduction_pct} %{courante.motif_reduction ? ` · ${courante.motif_reduction}` : ""}</Pastille> : null}
          {courante.statut !== "active" ? <Pastille ton="gris">{courante.statut}</Pastille> : null}
        </div>
      ) : inscriptions && peut("inscriptions.gerer") && annee ? (
        <Inscrire eleve={eleve} />
      ) : null}

      <AlerteSante alerte={eleve.alerte_sante} />
      <ResponsablesEleve eleve={eleve} espaceParents={!!config?.modules.includes("parents")} />
      <SortiesEleve eleve={eleve} />
      <SanteEleve eleve={eleve} />
      <DisciplineEleve eleve={eleve} />
      <CertificatsEleve eleve={eleve} />
      {config?.modules.includes("carte") ? <CartePorteMonnaie eleve={eleve} /> : null}
      {courante && peut("frais.voir") && config?.modules.includes("frais") ? <ServicesEleve inscription={courante} /> : null}
      {courante && peut("frais.voir") ? <Finances inscription={courante.id} /> : null}
      <Encaissement inscription={courante?.id ?? null} ouvert={encaisser} fermer={() => setEncaisser(false)} />
      <ModifierEleve eleve={edition ? eleve : null} fermer={() => setEdition(false)} />
    </div>
  );
}

function Inscrire({ eleve }: { eleve: Eleve }) {
  const rafraichir = useRafraichir();
  const { annee } = useAnneeActive();
  const { data: classes = [] } = useClasses(annee?.id);
  const [classe, setClasse] = useState("");
  const [reduction, setReduction] = useState("0");
  async function valider(e: FormEvent) {
    e.preventDefault();
    try {
      await post("/api/inscriptions", { eleve: eleve.id, classe: Number(classe), reduction_pct: Number(reduction) || 0 });
      toast.success("Élève inscrit : ses échéances ont été créées.");
      rafraichir("inscriptions", "eleves", "tableau-de-bord");
    } catch (err) {
      toast.error(messageErreur(err));
    }
  }
  return (
    <form onSubmit={valider} className="flex flex-wrap items-end gap-3 rounded-xl border border-or/40 bg-or-soft p-4">
      <p className="w-full text-sm font-medium text-[#5c4100]">{eleve.prenom} n'est pas encore inscrit pour {annee?.libelle}.</p>
      <Champ label="Classe" className="min-w-48 flex-1">
        <Choix required value={classe} onChange={(e) => setClasse(e.target.value)}>
          <option value="">Choisir…</option>
          {classes.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
        </Choix>
      </Champ>
      <Champ label="Réduction (%)" className="w-32"><Input type="number" min={0} max={100} value={reduction} onChange={(e) => setReduction(e.target.value)} /></Champ>
      <Button type="submit">Inscrire</Button>
    </form>
  );
}

function Finances({ inscription }: { inscription: number }) {
  const { peut } = useAuth();
  const { data: s } = useQuery({ queryKey: ["situation", inscription], queryFn: () => api<Situation>(`/api/inscriptions/${inscription}/situation`) });
  const { data: paiements } = useQuery({
    queryKey: ["paiements", "inscription", inscription],
    queryFn: async () => (await api<Page<Paiement>>(`/api/paiements?inscription=${inscription}`)).results,
  });
  const [aAnnuler, setAAnnuler] = useState<Paiement | null>(null);
  const [etaler, setEtaler] = useState(false);
  const aujourdhui = new Date().toLocaleDateString("sv-SE");

  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Indicateur icone={ReceiptText} valeur={fcfa(s?.total)} libelle="total de l'année" ton="bleu" />
        <Indicateur icone={Banknote} valeur={fcfa(s?.paye)} libelle="payé" />
        <Indicateur icone={ReceiptText} valeur={fcfa(s?.reste)} libelle="reste à payer" ton="or" />
        <Indicateur icone={Ban} valeur={fcfa(s?.en_retard)} libelle="en retard" ton="rose" />
      </div>

      <Section titre="Échéances" action={peut("frais.parametrer") && s && s.reste > 0
        ? <Button size="sm" variant="outline" onClick={() => setEtaler(true)}><CalendarRange /> Réétaler le reste dû</Button> : undefined}>
        <div className="overflow-hidden rounded-xl border border-border/80 bg-card shadow-carte">
          <Table>
            <TableHeader><TableRow><TableHead>Libellé</TableHead><TableHead>Avant le</TableHead><TableHead className="text-right">Montant</TableHead><TableHead className="text-right">Reste</TableHead><TableHead>État</TableHead></TableRow></TableHeader>
            <TableBody>
              {s?.echeances.map((e) => (
                <TableRow key={e.id}>
                  <TableCell className="font-medium">{e.libelle}</TableCell>
                  <TableCell>{date(e.date_limite)}</TableCell>
                  <TableCell className="text-right chiffres">{fcfa(e.montant)}</TableCell>
                  <TableCell className="text-right chiffres">{e.reste ? fcfa(e.reste) : "—"}</TableCell>
                  <TableCell>
                    {e.reste === 0 ? <Pastille ton="vert">Payée</Pastille>
                      : e.date_limite < aujourdhui ? <Pastille ton="rouge">En retard</Pastille>
                      : e.paye ? <Pastille ton="or">Partielle</Pastille>
                      : <Pastille ton="gris">À venir</Pastille>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {s && !s.echeances.length ? <p className="p-4 text-sm text-muted-foreground">Aucune échéance : la grille des frais était vide au moment de l'inscription.</p> : null}
        </div>
      </Section>

      {etaler && s && <Echeancier inscription={inscription} reste={s.reste} fermer={() => setEtaler(false)} />}

      <Section titre="Paiements">
        {paiements?.length ? (
          <Liste>
            {paiements.map((p) => (
              <div key={p.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <div className="font-medium">{p.numero_recu} <span className="font-normal text-muted-foreground">· {MOYENS[p.moyen]}{p.reference ? ` ${p.reference}` : ""}</span></div>
                  <div className="text-xs text-muted-foreground">
                    {dateHeure(p.encaisse_le)} · par {p.encaisse_par_nom}
                    {p.annule ? ` · annulé : ${p.motif_annulation}` : ""}
                  </div>
                </div>
                {p.annule ? <Pastille ton="rouge">Annulé</Pastille> : null}
                <span className={p.annule ? "font-semibold text-muted-foreground line-through chiffres" : "font-semibold chiffres"}>{fcfa(p.montant)}</span>
                <Button variant="ghost" size="sm" onClick={() => ouvrirDocument(`/recus/${p.id}`)}>Reçu</Button>
                {!p.annule && p.annulation_demandee_le ? <Pastille ton="or">Annulation demandée</Pastille> : null}
                {!p.annule && (peut("frais.annuler") || peut("frais.encaisser")) ? <Button variant="ghost" size="sm" className="text-destructive" onClick={() => setAAnnuler(p)}>Annuler</Button> : null}
              </div>
            ))}
          </Liste>
        ) : <EmptyState icon={Banknote} title="Aucun paiement" />}
      </Section>
      <Annulation paiement={aAnnuler} fermer={() => setAAnnuler(null)} />
    </>
  );
}

/**
 * Annulation à deux signatures : qui a encaissé (ou un caissier sans droit d'annuler) en fait la demande ;
 * une autre personne ayant le droit « frais.annuler » la valide. Le serveur fait respecter la règle.
 */
export function Annulation({ paiement, fermer }: { paiement: Paiement | null; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const { peut } = useAuth();
  const [motif, setMotif] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const demandee = !!paiement?.annulation_demandee_le;
  const valide = peut("frais.annuler") && !paiement?.par_moi?.encaisse && !paiement?.par_moi?.demande;
  useEffect(() => setMotif(paiement?.motif_annulation ?? ""), [paiement]);
  async function valider(e: FormEvent) {
    e.preventDefault();
    if (!paiement) return;
    setEnvoi(true);
    try {
      const r = await post<Paiement>(`/api/paiements/${paiement.id}/${valide ? "annuler" : "demander-annulation"}`, { motif });
      if (r.annule) toast.success(`Reçu ${paiement.numero_recu} annulé`);
      else toast.success("Demande enregistrée : une autre personne habilitée doit valider l'annulation.");
      rafraichir("situation", "paiements", "tableau-de-bord", "impayes", "caisse", "controle-caisse");
      setMotif("");
      fermer();
    } catch (err) {
      toast.error(messageErreur(err));
    } finally {
      setEnvoi(false);
    }
  }
  return (
    <Dialog open={!!paiement} onOpenChange={(o) => !o && fermer()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{valide ? "Annuler" : "Demander l'annulation du"} reçu {paiement?.numero_recu}</DialogTitle>
          <DialogDescription>
            {valide
              ? `Le paiement de ${fcfa(paiement?.montant)} restera visible comme « annulé » avec votre nom et le motif. Cette action est définitive.`
              : "Règle des quatre yeux : la personne qui encaisse n'annule jamais seule. Votre demande sera validée par un autre responsable."}
            {demandee ? ` Demandée par ${paiement?.annulation_demandee_par_nom}.` : ""}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={valider} className="space-y-4">
          <Champ label="Motif"><Input required value={motif} onChange={(e) => setMotif(e.target.value)} placeholder="ex. Erreur de montant, doublon…" /></Champ>
          <DialogFooter>
            <Button type="button" variant="secondary" onClick={fermer}>Retour</Button>
            <Button type="submit" variant="destructive" disabled={envoi || (demandee && !valide)}>
              {valide ? "Annuler le paiement" : demandee ? "Déjà demandée" : "Demander l'annulation"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Informations de la fiche (n'affiche que ce qui est renseigné). */
function FicheEleve({ eleve }: { eleve: Eleve }) {
  const lignes: [string, string][] = ([
    ["Nationalité", eleve.nationalite], ["Adresse", eleve.adresse], ["Arrivée dans l'école", eleve.date_entree ? date(eleve.date_entree) : ""],
    ["Établissement précédent", eleve.ancien_etablissement],
  ] as [string, string][]).filter(([, v]) => v);
  if (!lignes.length && !eleve.informations_medicales) return null;
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {lignes.length ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 rounded-xl border border-border/80 bg-card p-4 text-sm shadow-carte">
          {lignes.map(([l, v]) => <Fragment key={l}><dt className="text-muted-foreground">{l}</dt><dd>{v}</dd></Fragment>)}
        </dl>
      ) : null}
      {eleve.informations_medicales ? (
        <div className="flex gap-3 rounded-xl border border-[#f2c7d6] bg-[#fbe8ef] p-4 text-sm text-[#7a2244]">
          <HeartPulse className="size-5 shrink-0" />
          <div><div className="font-semibold">Santé</div><p className="whitespace-pre-line">{eleve.informations_medicales}</p></div>
        </div>
      ) : null}
    </div>
  );
}

function ModifierEleve({ eleve, fermer }: { eleve: Eleve | null; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const vide = { prenom: "", nom: "", sexe: "F", matricule: "", ien: "", date_naissance: "", lieu_naissance: "", nationalite: "", adresse: "",
    ancien_etablissement: "", date_entree: "", informations_medicales: "" };
  const [f, setF] = useState(vide);
  useEffect(() => {
    if (eleve) setF({ prenom: eleve.prenom, nom: eleve.nom, sexe: eleve.sexe, matricule: eleve.matricule, ien: eleve.ien, date_naissance: eleve.date_naissance ?? "",
      lieu_naissance: eleve.lieu_naissance, nationalite: eleve.nationalite, adresse: eleve.adresse, ancien_etablissement: eleve.ancien_etablissement,
      date_entree: eleve.date_entree ?? "", informations_medicales: eleve.informations_medicales });
  }, [eleve]);
  const champ = (k: keyof typeof vide) => ({ value: f[k], onChange: (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value }) });
  async function valider(e: FormEvent) {
    e.preventDefault();
    try {
      await patch(`/api/eleves/${eleve!.id}`, { ...f, date_naissance: f.date_naissance || null, date_entree: f.date_entree || null });
      toast.success("Fiche mise à jour");
      rafraichir("eleves");
      fermer();
    } catch (err) {
      toast.error(messageErreur(err));
    }
  }
  return (
    <Dialog open={!!eleve} onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader><DialogTitle>Fiche de {eleve?.prenom} {eleve?.nom}</DialogTitle></DialogHeader>
        <form onSubmit={valider} className="grid gap-4 sm:grid-cols-2">
          <Champ label="Prénom"><Input required {...champ("prenom")} /></Champ>
          <Champ label="Nom"><Input required {...champ("nom")} /></Champ>
          <Champ label="Sexe"><Choix {...champ("sexe")}><option value="F">Fille</option><option value="M">Garçon</option></Choix></Champ>
          <Champ label="Matricule"><Input required {...champ("matricule")} /></Champ>
          <Champ label="IEN" aide="Identifiant de l'Élève National, attribué par le ministère (PLANETE)."><Input {...champ("ien")} /></Champ>
          <Champ label="Date de naissance"><Input type="date" {...champ("date_naissance")} /></Champ>
          <Champ label="Lieu de naissance"><Input {...champ("lieu_naissance")} /></Champ>
          <Champ label="Nationalité"><Input {...champ("nationalite")} /></Champ>
          <Champ label="Adresse"><Input {...champ("adresse")} /></Champ>
          <Champ label="Date d'arrivée dans l'école"><Input type="date" {...champ("date_entree")} /></Champ>
          <Champ label="Établissement précédent"><Input {...champ("ancien_etablissement")} /></Champ>
          <Champ label="Informations médicales" className="sm:col-span-2"><Textarea rows={2} {...champ("informations_medicales")} /></Champ>
          <DialogFooter className="sm:col-span-2">
            <Button type="button" variant="secondary" onClick={fermer}>Annuler</Button>
            <Button type="submit">Enregistrer</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

type Plan = { libelle: string; montant: number; date_limite: string };

/** Échéancier souple : le reste dû est réparti en N nouvelles échéances (somme conservée, action journalisée). */
function Echeancier({ inscription, reste, fermer }: { inscription: number; reste: number; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const dansUnMois = new Date(Date.now() + 30 * 864e5).toLocaleDateString("sv-SE");
  const [nombre, setNombre] = useState("3");
  const [intervalle, setIntervalle] = useState("1");
  const [premiere, setPremiere] = useState(dansUnMois);
  const corps = { nombre: Number(nombre), intervalle_mois: Number(intervalle), premiere_date: premiere };
  const { data: apercu, error } = useQuery({
    queryKey: ["echeancier", inscription, corps],
    queryFn: () => post<{ total: number; plan: Plan[] }>(`/api/inscriptions/${inscription}/echeancier`, { ...corps, apercu: true }),
    enabled: Number(nombre) > 0 && !!premiere,
    retry: false,
  });
  const [envoi, setEnvoi] = useState(false);

  async function valider() {
    setEnvoi(true);
    try {
      await post(`/api/inscriptions/${inscription}/echeancier`, corps);
      toast.success("Nouvel échéancier enregistré");
      rafraichir("situation", "impayes", "tableau-de-bord");
      fermer();
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Réétaler {fcfa(reste)}</DialogTitle>
          <DialogDescription>Les échéances non payées sont remplacées ; ce qui a déjà été payé reste acquis.</DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-3 gap-3">
          <Champ label="Échéances"><Input type="number" min={1} max={24} value={nombre} onChange={(e) => setNombre(e.target.value)} /></Champ>
          <Champ label="Tous les"><Choix value={intervalle} onChange={(e) => setIntervalle(e.target.value)}>
            {[1, 2, 3].map((m) => <option key={m} value={m}>{m} mois</option>)}
          </Choix></Champ>
          <Champ label="1re échéance"><Input type="date" value={premiere} onChange={(e) => setPremiere(e.target.value)} /></Champ>
        </div>
        {error ? <p className="text-sm text-destructive">{messageErreur(error)}</p> : (
          <Liste>
            {apercu?.plan.map((p) => (
              <div key={p.libelle} className="flex justify-between px-3 py-2 text-sm">
                <span>{p.libelle} · avant le {date(p.date_limite)}</span><span className="font-medium chiffres">{fcfa(p.montant)}</span>
              </div>
            ))}
          </Liste>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={fermer}>Annuler</Button>
          <Button onClick={valider} disabled={envoi || !apercu}>Enregistrer l'échéancier</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
