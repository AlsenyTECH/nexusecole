import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import QRCode from "qrcode";
import { Button } from "@/components/ui/button";
import type { Certificat as TCertificat } from "@/components/Certificats";
import { api } from "@/lib/api";
import { espace } from "@/lib/ecole";
import { date } from "@/lib/format";

/** Certificat imprimable (A4) : texte officiel, signature numérique et QR code de vérification. */
export function Certificat() {
  const { id } = useParams();
  const { data: c, isError } = useQuery({ queryKey: ["certificat", id], queryFn: () => api<TCertificat>(`/api/certificats/${id}`) });
  const [qr, setQr] = useState("");
  const lien = c ? `${location.origin}${espace.base}/verifier-certificat/${c.code}` : "";
  useEffect(() => { if (lien) QRCode.toDataURL(lien, { margin: 1, width: 220 }).then(setQr); }, [lien]);

  if (isError) return <p className="p-8 text-center text-muted-foreground">Certificat introuvable ou accès refusé.</p>;
  if (!c) return <p className="p-8 text-center text-muted-foreground">Chargement…</p>;
  const d = c.contenu;
  const e = d.sexe === "F" ? "e" : "";
  const naissance = d.date_naissance ? `né${e} le ${date(d.date_naissance)}${d.lieu_naissance ? ` à ${d.lieu_naissance}` : ""}, ` : "";
  const identite = <><strong>{d.eleve}</strong>, {naissance}matricule {d.matricule}{d.ien ? `, IEN ${d.ien}` : ""}</>;

  return (
    <div className="clair bulletin-racine min-h-dvh bg-background p-4 md:p-10">
      <div className="no-print mx-auto mb-4 flex max-w-3xl justify-end gap-2">
        <Button variant="secondary" onClick={() => window.close()}>Fermer</Button>
        <Button onClick={() => window.print()}><Printer /> Imprimer</Button>
      </div>
      <article className="document relative mx-auto max-w-3xl overflow-hidden rounded-2xl border border-border bg-card p-10 text-[#14201c] shadow-carte">
        {c.annule_le ? (
          <div aria-hidden className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <span className="-rotate-[20deg] rounded-xl border-4 border-[#d03b3b] px-6 py-2 font-heading text-7xl font-bold text-[#d03b3b] opacity-25">ANNULÉ</span>
          </div>
        ) : null}
        <header className="flex items-start justify-between gap-4 border-b border-border pb-5">
          <div>
            <div className="font-heading text-xl font-semibold">{d.ecole}</div>
            <div className="text-sm text-muted-foreground">{d.ville}</div>
          </div>
          <div className="text-right text-sm text-muted-foreground">N° {d.numero}<br />Année scolaire {d.annee}</div>
        </header>
        <h1 className="my-8 text-center font-heading text-2xl font-semibold uppercase tracking-wide">{d.titre}</h1>
        <div className="space-y-4 text-[15px] leading-7">
          {c.type === "scolarite" ? (
            <p>Je soussigné(e), <strong>{d.signataire}</strong>, agissant pour le compte de l'établissement <strong>{d.ecole}</strong>,
              certifie que l'élève {identite}, est régulièrement inscrit{e} en classe de <strong>{d.classe}</strong> pour l'année
              scolaire <strong>{d.annee}</strong>.</p>
          ) : c.type === "radiation" ? (
            <p>Je soussigné(e), <strong>{d.signataire}</strong>, agissant pour le compte de l'établissement <strong>{d.ecole}</strong>,
              certifie que l'élève {identite}{d.classe ? <>, inscrit{e} en classe de <strong>{d.classe}</strong></> : null}, a été
              radié{e} des effectifs de l'établissement à la date du <strong>{date(d.date_sortie)}</strong>.</p>
          ) : (
            <p>Je soussigné(e), <strong>{d.signataire}</strong>, agissant pour le compte de l'établissement <strong>{d.ecole}</strong>,
              autorise l'élève {identite}{d.classe ? <>, ayant fréquenté la classe de <strong>{d.classe}</strong></> : null}, à quitter
              l'établissement à compter du <strong>{date(d.date_sortie)}</strong>
              {d.destination ? <> pour poursuivre sa scolarité à <strong>{d.destination}</strong></> : null}.</p>
          )}
          {d.motif ? <p>Motif : {d.motif}.</p> : null}
          <p>En foi de quoi, le présent certificat est délivré pour servir et valoir ce que de droit.</p>
        </div>
        <footer className="mt-12 flex items-end justify-between gap-6">
          <div className="flex items-center gap-3">
            {qr ? <img src={qr} alt="QR code de vérification" className="size-28" /> : null}
            <p className="max-w-56 text-xs text-muted-foreground">
              Document signé numériquement (Ed25519). Scannez le QR code pour vérifier qu'il est authentique, non modifié et toujours valable.
            </p>
          </div>
          <div className="text-right text-sm">
            Fait à {d.ville || "…"}, le {date(d.date)}<br />
            <span className="mt-1 inline-block font-medium">{d.signataire}</span>
            <div className="mt-14 text-xs text-muted-foreground">Signature et cachet</div>
          </div>
        </footer>
      </article>
    </div>
  );
}
