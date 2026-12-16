// Réponse de /api/accueil : chaque bloc n'existe que si la personne connectée y a droit (décidé par le serveur).

export type PieceDepense = { id: number; libelle: string; montant: number; categorie: string; fournisseur: string; saisie_par: string; date: string; a_moi: boolean };
export type PieceAdmission = { id: number; eleve: string; niveau: string; parent: string; recue_le: string };
export type PieceSignalement = { id: number; categorie: string; recu_le: string };
export type PieceAnnulation = { id: number; numero_recu: string; eleve: string; montant: number; demandee_par: string; motif: string; a_moi: boolean };
type Lot<T> = { total: number; pieces: T[] };

export type Parapheur = {
  total: number;
  depenses?: Lot<PieceDepense>; admissions?: Lot<PieceAdmission>; signalements?: Lot<PieceSignalement>; annulations?: Lot<PieceAnnulation>;
};
export type AppelClasse = { id: number; nom: string; effectif: number; fait: boolean; absents: number; retards: number };
export type Presence = {
  creneau: "matin" | "apres_midi"; classes: number; appels_faits: number; inscrits: number; absents: number; retards: number;
  taux: number | null; par_classe: AppelClasse[];
};
export type AbsenceAJustifier = { id: number; eleve: string; eleve_id: number; classe: string; date: string; creneau: string };
export type PaiementRecent = { id: number; numero_recu: string; eleve: string; montant: number; moyen: string; encaisse_le: string };
export type Finances = {
  encaisse_jour: number; encaisse_semaine: number; encaisse_mois: number; impayes: number; familles_en_retard: number;
  semaines: { debut: string; total: number }[]; derniers_paiements: PaiementRecent[];
};
// Les totaux en espèces valent null pour qui clôture sa caisse « à l'aveugle » (especes_masquees).
export type MaCaisse = {
  nombre: number; total: number | null; especes_masquees: boolean;
  par_moyen: { moyen: string; libelle: string; total: number | null; nombre: number }[];
  premier_recu: string | null; derniere_cloture: string | null; derniers: PaiementRecent[];
};
export type CoursDuJour = {
  cours: number; classe_id: number; classe: string; matiere: string; debut: string; fin: string; salle: string;
  cahier_fait: boolean; appel_fait: boolean;
};
export type EvaluationANoter = { id: number; titre: string; classe: string; classe_id: number; matiere: string; cours: number; date: string; notes: number; effectif: number };
export type MaJournee = { cours: CoursDuJour[]; a_noter: EvaluationANoter[]; nb_cours: number };
export type Portail = { passages: number; refuses: number; derniers: { eleve: string; lieu: string; autorise: boolean; le: string }[] };

export type DonneesAccueil = {
  jour: string; annee: string | null; eleves_inscrits: number; classes: number; filles: number;
  parapheur?: Parapheur; presence?: Presence; sans_justificatif?: { total: number; absences: AbsenceAJustifier[] };
  finances?: Finances; ma_caisse?: MaCaisse; cahiers?: { cours: number; a_jour: number; en_retard: number };
  ma_journee?: MaJournee; portail?: Portail;
};
