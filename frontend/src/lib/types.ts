export type Config = {
  nom: string; ville: string; groupe?: string; logo_url: string; couleur_primaire: string; couleur_secondaire: string;
  modules: string[]; statut: string; lecture_seule: boolean;
  pays: string; indicatif: string; chiffres_telephone: number; devise: string;
};
export type Moi = {
  id: number; email: string; prenom: string; nom: string; telephone: string; role: string; role_nom?: string; permissions?: string[];
};
export type Annee = {
  id: number; libelle: string; debut: string; fin: string; active: boolean;
  statut: "preparation" | "active" | "cloturee"; statut_libelle: string;
};
export type Classe = { id: number; annee: number; nom: string; niveau: string; bareme: number; effectif: number };
export type Eleve = {
  id: number; matricule: string; ien: string; prenom: string; nom: string; sexe: "F" | "M"; date_naissance: string | null;
  lieu_naissance: string; nationalite: string; adresse: string; ancien_etablissement: string; date_entree: string | null;
  informations_medicales: string; classe: number | null; classe_nom: string | null; telephone_parent: string;
  telephone_contact: string; actif: boolean; sortie_autonome?: boolean;
  alerte_sante?: { niveau: "surveiller" | "vital"; texte: string } | null;
};
export type Responsable = {
  id: number; prenom: string; nom: string; telephone: string; telephone2: string; email: string; profession: string; adresse: string;
  acces: { email: string; actif: boolean; derniere_connexion: string | null } | null;
  enfants: { eleve: number; nom: string; lien: string }[];
};
export type LienResponsable = {
  id: number; eleve: number; responsable: Responsable; lien: "pere" | "mere" | "tuteur" | "autre"; lien_libelle: string;
  contact_principal: boolean; acces_app: boolean; peut_recuperer?: boolean;
};
export type Droit = { code: string; groupe: string; libelle: string };
export type RoleEcole = {
  id: number; code: string | null; nom: string; description: string; permissions: string[]; systeme: boolean;
  tous_droits: boolean; nb_comptes: number;
};
export type Inscription = {
  id: number; eleve: number; eleve_nom: string; classe: number; classe_nom: string; annee: number;
  date_inscription: string; statut: string; reduction_pct: number; motif_reduction: string;
};
export type Echeance = { id: number; libelle: string; montant: number; date_limite: string; paye: number; reste: number };
export type Situation = {
  inscription: number; eleve: string; classe: string; total: number; paye: number; reste: number; en_retard: number;
  echeances: Echeance[];
  // Pour le guichet : le nom sans le matricule, et le responsable à joindre (seulement si on a le droit de voir les élèves)
  eleve_id: number; nom: string; matricule: string; responsable: { nom: string; telephone: string } | null;
};
export type Paiement = {
  id: number; numero_recu: string; inscription: number; eleve: string; montant: number; moyen: string; reference: string;
  observation: string; encaisse_par_nom: string; encaisse_le: string; annule: boolean; motif_annulation: string; annule_le: string | null;
  annulation_demandee_le?: string | null; annulation_demandee_par_nom?: string | null;
  par_moi?: { encaisse: boolean; demande: boolean };
};
export type Frais = {
  id: number; annee: number; libelle: string; categorie: string; montant: number; periodicite: "unique" | "mensuel";
  nombre_echeances: number; premiere_echeance: string; niveaux: string[]; obligatoire: boolean; actif: boolean;
};
export type Personnel = {
  id: number; email: string; prenom: string; nom: string; telephone: string; role: string; role_ecole: number | null; role_nom: string;
  is_active: boolean; last_login: string | null;
};
export type Affectation = { cours: number; classe: number; classe_nom: string; matiere: number; matiere_nom: string; coefficient: number };
export type Enseignant = Personnel & {
  statut: "permanent" | "vacataire" | "stagiaire"; matieres: number[]; diplome: string; date_arrivee: string | null;
  affectations: Affectation[];
};
export type Creneau = {
  id: number; cours: number; classe: number; classe_nom: string; matiere_nom: string; enseignant_nom: string;
  jour: number; debut: string; fin: string; salle: string;
};
export type Periode = { id: number; annee: number; nom: string; ordre: number; debut: string; fin: string };
export type Matiere = { id: number; nom: string; code: string; lourde: boolean; salle: number | null };
export type Cours = {
  id: number; classe: number; classe_nom: string; matiere: number; matiere_nom: string; coefficient: string;
  enseignant: number | null; enseignant_nom: string; volume_horaire: number | null; decoupage: string;
  lourde: boolean | null; lourde_effective: boolean;
};
export type Evaluation = {
  id: number; cours: number; periode: number; type: "devoir" | "composition"; titre: string; date: string; sur: number;
  nb_notes: number; a_valider: number; heure_debut: string | null; heure_fin: string | null; salle: string; programme: string;
  classe: number; classe_nom: string; matiere_nom: string; enseignant_nom: string;
};
export type LigneNote = { inscription: number; eleve: string; matricule: string; valeur: number | null; absent: boolean; statut: string | null };
export type ResultatMatiere = {
  cours: number; matiere: string; coefficient: number; enseignant: string; devoirs: number | null; composition: number | null;
  moyenne: number | null; points: number | null; rang: number | null;
};
export type ResultatEleve = {
  inscription: number; eleve: string; matricule: string; ien?: string; prenom: string; nom: string; matieres: ResultatMatiere[];
  moyenne: number | null; rang: number | null; mention: string; absences: number; absences_justifiees: number; retards: number;
};
export type Resultats = {
  classe: string; periode: string; annee: string; bareme: number; effectif: number; verrouille: boolean;
  statistiques: { moyenne_classe: number | null; plus_forte: number | null; plus_faible: number | null; admis: number };
  eleves: ResultatEleve[];
};
export type Bulletin = {
  id: number; inscription: number; periode: number; empreinte: string; code: string; emis_le: string;
  annule_le?: string | null; motif_annulation?: string;
  contenu: Omit<ResultatEleve, "inscription" | "prenom" | "nom"> & {
    ecole: string; annee: string; periode: string; classe: string; effectif: number; bareme: number;
    statistiques: Resultats["statistiques"]; appreciation?: string;
  };
};

/* ---- Générateur d'emplois du temps ---- */
export type Case = [number, number]; // [jour 1..6, indice de l'heure]
export type GrilleEcole = { heures: string[]; ouverts: Case[]; classes?: { id: number; nom: string; ouverts: Case[] | null }[] };
export type SalleSpecialisee = { id: number; nom: string; nombre: number; matieres: string[] };
export type Disponibilite = {
  enseignant: number; nom: string; statut: string; indispo: Case[]; prefere: Case[];
  proposition: { indispo: Case[]; prefere: Case[]; le: string } | null; valide_le: string | null;
};
export type Diagnostic = {
  erreurs: string[]; alertes: string[];
  charge: { seances: number; heures: number; creneaux_ouverts: number; classes: number; professeurs: number };
  cours_sans_volume?: number; cours_sans_enseignant?: number; propositions_en_attente?: number; heures?: string[];
};
export type Placement = {
  cours: number; classe: string; matiere: string; prof: number | null; prof_nom: string; jour: number; heure: number; duree: number; salle: string;
};
export type Proposition = { numero: number; score: number; optimal: boolean; faiblesses: string[]; placements: Placement[] };
export type GenerationEDT = {
  id: number; annee: number; statut: "en_cours" | "terminee" | "impossible" | "echec"; diagnostic: Diagnostic;
  propositions: Proposition[]; message: string; progression: number; publiee: number | null; cree_par_nom: string;
  cree_le: string; termine_le: string | null;
};
