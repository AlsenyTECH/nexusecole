import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { api, ErreurApi } from "@/lib/api";
import { date } from "@/lib/format";

type Reponse = {
  authentique: boolean; en_vigueur: boolean; annule_le: string | null; titre: string; numero: string; ecole: string; ville: string;
  eleve: string; date_naissance: string; classe: string; annee: string; date_sortie: string; destination: string; emis_le: string;
};

/** Page publique ouverte par le QR code d'un certificat (aucune connexion nécessaire). */
export function VerificationCertificat() {
  const { code } = useParams();
  const { data, error } = useQuery({ queryKey: ["verifier-certificat", code], retry: false, queryFn: () => api<Reponse>(`/api/verifier-certificat/${code}`) });
  const introuvable = error instanceof ErreurApi && error.status === 404;
  const valide = data?.authentique && data.en_vigueur;
  const titre = !data ? "Certificat non valide" : !data.authentique ? "Certificat falsifié" : data.en_vigueur ? "Certificat authentique" : "Certificat annulé";
  const detail = !data ? "Aucun certificat ne correspond à ce code." : !data.authentique ? "Le contenu ne correspond pas à la signature de l'établissement."
    : data.en_vigueur ? "Émis par l'établissement, non modifié et toujours valable." : `Émis par l'établissement, puis annulé le ${date(data.annule_le)}.`;

  return (
    <div className="grid min-h-dvh place-items-center bg-background p-5">
      <div className="w-full max-w-md overflow-hidden rounded-2xl border border-border bg-card shadow-haute">
        {data || introuvable ? (
          <>
            <div className={`flex items-center gap-3 p-5 text-white ${valide ? "bg-[#0b7a3e]" : data?.authentique ? "bg-[#9a6a00]" : "bg-[#b42323]"}`}>
              {valide ? <ShieldCheck className="size-9" /> : <ShieldAlert className="size-9" />}
              <div>
                <div className="font-heading text-xl font-semibold">{titre}</div>
                <div className="text-sm text-white/85">{detail}</div>
              </div>
            </div>
            {data ? (
              <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 p-5 text-sm">
                <dt className="text-muted-foreground">Document</dt><dd className="font-medium">{data.titre} n° {data.numero}</dd>
                <dt className="text-muted-foreground">Établissement</dt><dd className="font-medium">{data.ecole}{data.ville ? `, ${data.ville}` : ""}</dd>
                <dt className="text-muted-foreground">Élève</dt><dd className="font-medium">{data.eleve}</dd>
                {data.date_naissance ? <><dt className="text-muted-foreground">Né(e) le</dt><dd>{date(data.date_naissance)}</dd></> : null}
                <dt className="text-muted-foreground">Classe</dt><dd>{data.classe || "—"} · {data.annee}</dd>
                {data.date_sortie ? <><dt className="text-muted-foreground">Départ le</dt><dd>{date(data.date_sortie)}</dd></> : null}
                {data.destination ? <><dt className="text-muted-foreground">Vers</dt><dd>{data.destination}</dd></> : null}
                <dt className="text-muted-foreground">Émis le</dt><dd>{date(data.emis_le)}</dd>
              </dl>
            ) : null}
            <p className="border-t border-border px-5 py-3 text-xs text-muted-foreground">
              Vérifiez que ces informations correspondent au document papier présenté. Signature Ed25519 · NexusEcole
            </p>
          </>
        ) : <p className="p-8 text-center text-muted-foreground">Vérification…</p>}
      </div>
    </div>
  );
}
