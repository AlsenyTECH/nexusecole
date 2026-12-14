import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarOff, Pencil, Plus, Trash2, TriangleAlert, UserRoundX } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Champ, Choix, EnTete, Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, messageErreur, patch, post, supprimer } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { aujourdhui, date, fcfa } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";

export type Employe = {
  id: number; prenom: string; nom: string; nom_complet: string; fonction: string; contrat: string; contrat_libelle: string; a_l_heure: boolean;
  actif: boolean; telephone: string; date_embauche: string | null; a_un_compte: boolean; cumul_requis: boolean; cumul_reference: string;
  cumul_expire: string | null; alerte_cumul: string; salaire_base?: number; taux_horaire?: number; indemnite_transport?: number;
  parts?: number; cadre?: boolean; numero_social?: string; moyen_paiement?: string; numero_paiement?: string;
};
type Code = { code: string; libelle: string };
export type Fiches = { employes: Employe[]; contrats: Code[]; moyens: Code[] };
type Ligne = {
  employe: number; nom: string; fonction: string; contrat_libelle: string; a_l_heure: boolean; enseigne: boolean; heures_prevues: number;
  heures_prevues_mois: number; heures_absence: number; heures_remplacement: number; heures_faites: number; jours_sans_appel: number;
  dernier_sans_appel: string | null; alerte_cumul: string; taux_horaire: number | null; a_payer: number | null;
};
type Etat = { libelle: string; jours_de_cours: number; jours_passes: number; employes: Ligne[]; jours_sans_cours: { id: number; debut: string; fin: string; libelle: string }[] };
type Absence = { id: number; employe: number; nom: string; date: string; heures: number; motif: string; justifiee: boolean; remplacant: number | null; remplacant_nom: string; heures_remplacees: number };

/** Présence du personnel : heures dues d'après l'emploi du temps, absences, remplacements, état mensuel des vacations. */
export function PersonnelRH() {
  const { peut } = useAuth();
  const rafraichir = useRafraichir();
  const [mois, setMois] = useState(aujourdhui().slice(0, 7));
  const [absence, setAbsence] = useState(false);
  const [fiche, setFiche] = useState<Employe | "nouvelle" | null>(null);
  const paie = peut("paie.gerer");
  const { data: etat } = useQuery({ queryKey: ["rh-etat", mois], queryFn: () => api<Etat>(`/api/rh/etat?mois=${mois}`) });
  const { data: absences = [] } = useQuery({ queryKey: ["rh-absences", mois], queryFn: () => api<Absence[]>(`/api/rh/absences?mois=${mois}`) });
  const { data: fiches } = useQuery({ queryKey: ["rh-employes"], queryFn: () => api<Fiches>("/api/rh/employes") });

  async function retirer(a: Absence) {
    if (!confirm(`Retirer l'absence de ${a.nom} du ${date(a.date)} ?`)) return;
    try { await supprimer(`/api/rh/absences/${a.id}`); rafraichir("rh-etat", "rh-absences"); } catch (e) { toast.error(messageErreur(e)); }
  }
  async function fermer() {
    const debut = prompt("Premier jour sans cours (AAAA-MM-JJ) ?", aujourdhui());
    if (!debut) return;
    const fin = prompt("Dernier jour sans cours (AAAA-MM-JJ) ?", debut) || debut;
    const libelle = prompt("Motif (vacances, férié, fermeture…) ?", "Jour férié");
    if (!libelle) return;
    try { await post("/api/rh/jours-sans-cours", { debut, fin, libelle }); rafraichir("rh-etat"); } catch (e) { toast.error(messageErreur(e)); }
  }
  async function rouvrir(id: number) {
    try { await supprimer(`/api/rh/jours-sans-cours/${id}`); rafraichir("rh-etat"); } catch (e) { toast.error(messageErreur(e)); }
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Personnel et vacations" sousTitre="Les heures dues viennent de l'emploi du temps ; vous ne notez que les absences et les remplacements."
        actions={<>
          <Input type="month" value={mois} max={aujourdhui().slice(0, 7)} onChange={(e) => setMois(e.target.value || aujourdhui().slice(0, 7))} className="h-9 w-auto" aria-label="Mois" />
          {paie ? <Button variant="outline" onClick={() => setFiche("nouvelle")}><Plus /> Ajouter une personne</Button> : null}
          <Button onClick={() => setAbsence(true)}><UserRoundX /> Noter une absence</Button>
        </>} />

      <Section titre={etat ? `État de ${etat.libelle} · ${etat.jours_passes} jour${etat.jours_passes > 1 ? "s" : ""} de cours écoulé${etat.jours_passes > 1 ? "s" : ""} sur ${etat.jours_de_cours}` : "État du mois"}>
        <Liste>
          {etat?.employes.map((l) => {
            const [prenom, ...reste] = l.nom.split(" ");
            const f = fiches?.employes.find((e) => e.id === l.employe);
            return (
              <div key={l.employe} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
                <Avatar prenom={prenom} nom={reste.join(" ")} />
                <div className="min-w-0 flex-1">
                  <div className="font-medium">{l.nom} <span className="text-xs font-normal text-muted-foreground">· {l.fonction || "—"} · {l.contrat_libelle}</span></div>
                  <div className="text-xs text-muted-foreground">
                    {l.enseigne ? `${l.heures_prevues} h prévues` : "Pas de cours à l'emploi du temps"}
                    {l.heures_absence ? ` · ${l.heures_absence} h d'absence` : ""}
                    {l.heures_remplacement ? ` · ${l.heures_remplacement} h de remplacement` : ""}
                    {l.jours_sans_appel ? ` · ${l.jours_sans_appel} jour${l.jours_sans_appel > 1 ? "s" : ""} de cours sans appel` : ""}
                  </div>
                </div>
                {l.alerte_cumul ? <Pastille ton="rouge"><TriangleAlert className="size-3" /> {l.alerte_cumul}</Pastille> : null}
                {l.enseigne || l.heures_remplacement ? <Pastille ton="bleu">{l.heures_faites} h faites</Pastille> : null}
                {l.a_payer !== null ? <span className="chiffres w-28 text-right font-semibold">{fcfa(l.a_payer)}</span> : null}
                {paie && f ? <Button size="icon" variant="ghost" aria-label="Fiche" onClick={() => setFiche(f)}><Pencil /></Button> : null}
              </div>
            );
          })}
        </Liste>
        <p className="mt-2 text-xs text-muted-foreground">
          « Jours de cours sans appel » : la personne avait cours, n'a pas fait l'appel et aucune absence n'est notée. À vérifier, ce n'est pas une preuve d'absence.
        </p>
      </Section>

      <Section titre="Absences et remplacements du mois">
        {absences.length ? (
          <Liste>
            {absences.map((a) => (
              <div key={a.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm">
                <span className="w-24 text-xs text-muted-foreground">{date(a.date)}</span>
                <div className="min-w-0 flex-1">
                  <span className="font-medium">{a.nom}</span> · {a.heures} h{a.motif ? ` · ${a.motif}` : ""}
                  {a.remplacant_nom ? <span className="text-muted-foreground"> — remplacé par {a.remplacant_nom} ({a.heures_remplacees} h)</span> : null}
                </div>
                <Pastille ton={a.justifiee ? "vert" : "or"}>{a.justifiee ? "Justifiée" : "Non justifiée"}</Pastille>
                <Button size="icon" variant="ghost" aria-label="Retirer" onClick={() => retirer(a)}><Trash2 /></Button>
              </div>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Aucune absence notée ce mois-ci.</p>}
      </Section>

      <Section titre="Jours sans cours" action={<Button size="sm" variant="outline" onClick={fermer}><CalendarOff /> Ajouter</Button>}>
        {etat?.jours_sans_cours.length ? (
          <Liste>
            {etat.jours_sans_cours.map((j) => (
              <div key={j.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                <span className="min-w-0 flex-1"><span className="font-medium">{j.libelle}</span> · {date(j.debut)}{j.fin !== j.debut ? ` → ${date(j.fin)}` : ""}</span>
                <Button size="icon" variant="ghost" aria-label="Retirer" onClick={() => rouvrir(j.id)}><Trash2 /></Button>
              </div>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Déclarez les vacances et les jours fériés : aucune heure n'est comptée ces jours-là.</p>}
      </Section>

      {absence && fiches ? <NouvelleAbsence employes={fiches.employes} fermer={() => setAbsence(false)} /> : null}
      {fiche && fiches ? <FicheEmploye fiche={fiche === "nouvelle" ? null : fiche} listes={fiches} fermer={() => setFiche(null)} /> : null}
    </div>
  );
}

function NouvelleAbsence({ employes, fermer }: { employes: Employe[]; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const [f, setF] = useState({ employe: "", date: aujourdhui(), heures: "", motif: "", justifiee: false, remplacant: "" });
  async function noter(e: FormEvent) {
    e.preventDefault();
    try {
      await post("/api/rh/absences", { ...f, remplacant: f.remplacant || null });
      toast.success("Absence notée");
      rafraichir("rh-etat", "rh-absences");
      fermer();
    } catch (err) { toast.error(messageErreur(err)); }
  }
  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent>
        <DialogHeader><DialogTitle>Noter une absence</DialogTitle><DialogDescription>Indiquez qui a remplacé : ses heures lui seront comptées.</DialogDescription></DialogHeader>
        <form onSubmit={noter} className="grid gap-4 sm:grid-cols-2">
          <Champ label="Qui était absent ?" className="sm:col-span-2">
            <Choix required value={f.employe} onChange={(e) => setF({ ...f, employe: e.target.value })}>
              <option value="">Choisir…</option>{employes.map((p) => <option key={p.id} value={p.id}>{p.nom_complet} — {p.fonction}</option>)}
            </Choix>
          </Champ>
          <Champ label="Jour"><Input type="date" required value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Champ>
          <Champ label="Heures non assurées" aide="Vide : toutes ses heures de cours du jour">
            <Input inputMode="decimal" value={f.heures} onChange={(e) => setF({ ...f, heures: e.target.value.replace(",", ".") })} />
          </Champ>
          <Champ label="Motif" className="sm:col-span-2"><Input value={f.motif} onChange={(e) => setF({ ...f, motif: e.target.value })} placeholder="Maladie, permission, formation…" /></Champ>
          <Champ label="Remplacé par" className="sm:col-span-2">
            <Choix value={f.remplacant} onChange={(e) => setF({ ...f, remplacant: e.target.value })}>
              <option value="">Personne (heures perdues)</option>
              {employes.filter((p) => String(p.id) !== f.employe).map((p) => <option key={p.id} value={p.id}>{p.nom_complet}</option>)}
            </Choix>
          </Champ>
          <label className="flex items-center gap-2 text-sm sm:col-span-2"><Switch checked={f.justifiee} onCheckedChange={(v) => setF({ ...f, justifiee: v })} /> Absence justifiée (aucune retenue sur le salaire)</label>
          <DialogFooter className="sm:col-span-2"><Button type="button" variant="outline" onClick={fermer}>Annuler</Button><Button type="submit">Noter</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function FicheEmploye({ fiche, listes, fermer }: { fiche: Employe | null; listes: Fiches; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const [f, setF] = useState({
    prenom: fiche?.prenom ?? "", nom: fiche?.nom ?? "", fonction: fiche?.fonction ?? "", telephone: fiche?.telephone ?? "",
    contrat: fiche?.contrat ?? "cdi", date_embauche: fiche?.date_embauche ?? "", salaire_base: String(fiche?.salaire_base ?? ""),
    taux_horaire: String(fiche?.taux_horaire ?? ""), indemnite_transport: String(fiche?.indemnite_transport ?? ""),
    parts: String(fiche?.parts ?? 1), cadre: fiche?.cadre ?? false, numero_social: fiche?.numero_social ?? "",
    moyen_paiement: fiche?.moyen_paiement ?? "wave", numero_paiement: fiche?.numero_paiement ?? "", actif: fiche?.actif ?? true,
    cumul_requis: fiche?.cumul_requis ?? false, cumul_reference: fiche?.cumul_reference ?? "", cumul_expire: fiche?.cumul_expire ?? "",
  });
  const aLHeure = f.contrat === "vacataire" || f.contrat === "journalier";
  const texte = (cle: keyof typeof f, label: string, extra: Record<string, unknown> = {}) => (
    <Champ label={label}><Input value={String(f[cle])} onChange={(e) => setF({ ...f, [cle]: e.target.value })} {...extra} /></Champ>
  );
  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    try {
      if (fiche) await patch(`/api/rh/employes/${fiche.id}`, f); else await post("/api/rh/employes", f);
      toast.success("Fiche enregistrée");
      rafraichir("rh-employes", "rh-etat", "paie");
      fermer();
    } catch (err) { toast.error(messageErreur(err)); }
  }
  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[90dvh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{fiche ? fiche.nom_complet : "Nouvelle personne"}</DialogTitle>
          <DialogDescription>Enseignant, vacataire, gardien, agent d'entretien… Un compte dans l'application n'est pas nécessaire.</DialogDescription>
        </DialogHeader>
        <form onSubmit={enregistrer} className="grid gap-4 sm:grid-cols-2">
          {texte("prenom", "Prénom")}{texte("nom", "Nom", { required: true })}
          {texte("fonction", "Fonction")}{texte("telephone", "Téléphone")}
          <Champ label="Contrat"><Choix value={f.contrat} onChange={(e) => setF({ ...f, contrat: e.target.value })}>{listes.contrats.map((c) => <option key={c.code} value={c.code}>{c.libelle}</option>)}</Choix></Champ>
          {texte("date_embauche", "Date d'embauche", { type: "date" })}
          {aLHeure ? texte("taux_horaire", "Rémunération d'une heure (FCFA)", { inputMode: "numeric" }) : texte("salaire_base", "Salaire brut mensuel (FCFA)", { inputMode: "numeric" })}
          {aLHeure ? <div /> : texte("indemnite_transport", "Indemnité de transport (FCFA)", { inputMode: "numeric" })}
          {aLHeure ? null : (
            <>
              <Champ label="Parts fiscales" aide="1 pour un célibataire ; + 1 pour le conjoint sans revenu ; + 0,5 par enfant (5 au plus)">
                <Choix value={f.parts} onChange={(e) => setF({ ...f, parts: e.target.value })}>{[1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5].map((p) => <option key={p} value={p}>{String(p).replace(".", ",")}</option>)}</Choix>
              </Champ>
              {texte("numero_social", "Matricule IPRES / CSS")}
              <label className="flex items-center gap-2 text-sm sm:col-span-2"><Switch checked={f.cadre} onCheckedChange={(v) => setF({ ...f, cadre: v })} /> Cadre (cotise au régime complémentaire de l'IPRES)</label>
            </>
          )}
          <Champ label="Payé par"><Choix value={f.moyen_paiement} onChange={(e) => setF({ ...f, moyen_paiement: e.target.value })}>{listes.moyens.map((c) => <option key={c.code} value={c.code}>{c.libelle}</option>)}</Choix></Champ>
          {texte("numero_paiement", "Numéro Wave / Orange Money ou RIB")}
          <label className="flex items-center gap-2 text-sm sm:col-span-2"><Switch checked={f.cumul_requis} onCheckedChange={(v) => setF({ ...f, cumul_requis: v })} /> Agent de l'État : une autorisation de cumul est exigée</label>
          {f.cumul_requis ? <>{texte("cumul_reference", "Référence de l'autorisation")}{texte("cumul_expire", "Valable jusqu'au", { type: "date" })}</> : null}
          {fiche ? <label className="flex items-center gap-2 text-sm sm:col-span-2"><Switch checked={f.actif} onCheckedChange={(v) => setF({ ...f, actif: v })} /> En poste (décochez au départ de la personne)</label> : null}
          <DialogFooter className="sm:col-span-2"><Button type="button" variant="outline" onClick={fermer}>Annuler</Button><Button type="submit">Enregistrer</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
