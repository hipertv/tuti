import { useEffect, useState, type FormEvent } from "react";
import { Building2 } from "lucide-react";
import pb from "@/lib/pocketbase/client";
import { useAuth } from "@/contexts/AuthContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";

const endpoint = "/api/gestor/identity";
const slugPattern = "[a-z0-9][a-z0-9-]{1,28}[a-z0-9]";

async function portal(path: string, action: string, body: object, csrf = "") {
  const response = await fetch(path + "api/identity." + action, {
    method: "POST",
    credentials: "same-origin",
    redirect: "error",
    cache: "no-store",
    headers: { "Content-Type": "application/json", ...(csrf ? { "X-CSRF": csrf } : {}) },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error("Ingresso indisponível");
  return response.json();
}

export function PortalIdentity() {
  const { user } = useAuth();
  const [available, setAvailable] = useState(false);
  const [slug, setSlug] = useState("");
  const [linking, setLinking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState("");
  const valid = new RegExp("^" + slugPattern + "$").test(slug);
  const path = "/gestor-saas/empresa/" + slug + "/";

  useEffect(() => {
    let active = true;
    setAvailable(false);
    if (!user?.verified || new URL(pb.buildURL(endpoint), location.href).origin !== location.origin)
      return;
    void pb
      .send<{ available: boolean }>(endpoint, {
        method: "POST",
        body: { purpose: "available" },
        requestKey: null,
        redirect: "error",
      })
      .then((result) => {
        if (active) setAvailable(result.available === true);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [user?.id, user?.verified]);

  if (!available) return null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !valid) return;
    const input = event.currentTarget.elements.namedItem("confirmation") as HTMLInputElement | null;
    const password = input?.value;
    if (input) input.value = "";
    setBusy(true);
    setIssue("");
    try {
      const purpose = linking ? "link" : "login";
      const csrf = linking ? (await portal(path, "status", {})).csrf : "";
      const { challenge } = await portal(path, "begin", { purpose }, csrf);
      const proof = await pb.send<{ collection: string; subject: string; proof: string }>(
        endpoint,
        {
          method: "POST",
          body: { slug, challenge, purpose },
          requestKey: null,
          redirect: "error",
        },
      );
      if (proof.subject !== user.id) throw new Error("Conta alterada");
      const result = await portal(
        path,
        "finish",
        {
          purpose,
          challenge,
          collection: proof.collection,
          subject: proof.subject,
          proof: proof.proof,
          ...(linking ? { password } : {}),
        },
        csrf,
      );
      if (result.ok !== true) throw new Error("Ingresso não confirmado");
      location.assign(path);
    } catch {
      setIssue(
        linking
          ? "Confira o identificador, a sessão do titular no portal, os e-mails verificados, a senha e a licença. Se já houver um vínculo, consulte a conta no portal."
          : "Confira a empresa, o vínculo e a licença. Para renovar, entre diretamente no portal.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog onOpenChange={() => setIssue("")}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className="h-8 w-full gap-2 text-xs">
          <Building2 className="size-4" /> Portal da empresa
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {linking ? "Vincular minha conta ao portal" : "Entrar no portal da empresa"}
          </DialogTitle>
          <DialogDescription>
            {linking
              ? "Entre primeiro como titular no portal da empresa neste navegador. Confirme a senha do portal para permitir novos acessos pela sua conta verificada do Gestor. Os dois e-mails confirmados devem coincidir."
              : "Use sua conta já vinculada. Este ingresso vale por até dez minutos. Saia de cada área separadamente."}
          </DialogDescription>
        </DialogHeader>
        <form className="grid gap-4" onSubmit={submit}>
          <label className="grid gap-2 text-sm">
            Identificador da empresa
            <Input
              required
              disabled={busy}
              pattern={slugPattern}
              maxLength={30}
              value={slug}
              onChange={(e) => {
                setSlug(e.target.value.toLowerCase());
                setIssue("");
              }}
            />
          </label>
          {valid && (
            <a
              href={path}
              target="_blank"
              rel="noreferrer"
              className="text-sm text-primary underline"
            >
              Abrir acesso direto do titular
            </a>
          )}
          {linking && (
            <label className="grid gap-2 text-sm">
              Senha atual do portal
              <Input
                required
                name="confirmation"
                type="password"
                autoComplete="current-password"
                maxLength={256}
                disabled={busy}
              />
            </label>
          )}
          {issue && (
            <p role="alert" className="text-sm text-destructive">
              {issue}
            </p>
          )}
          <Button disabled={busy || !valid}>
            {busy ? "Conferindo…" : linking ? "Confirmar vínculo" : "Entrar com o Gestor"}
          </Button>
          <Button
            variant="outline"
            type="button"
            disabled={busy}
            onClick={() => {
              setLinking(!linking);
              setIssue("");
            }}
          >
            {linking ? "Voltar ao ingresso" : "Vincular minha conta"}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
