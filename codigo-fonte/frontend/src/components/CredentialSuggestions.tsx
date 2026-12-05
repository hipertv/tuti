import { useState } from "react";
import { Copy, KeyRound, RefreshCw } from "lucide-react";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "./ui/dialog";
import { XuiStrongPasswordField } from "./XuiStrongPasswordField";
import { XuiCommercialNumber } from "./XuiCommercialNumber";
import { generateIdentifier, type IdentifierMode } from "../lib/xuiStrongPassword";
import { toast } from "sonner";

function Fields() {
  const [mode, setMode] = useState<IdentifierMode>("mixed");
  const [size, setSize] = useState("12");
  const [name, setName] = useState("");
  const [blocked, setBlocked] = useState("");
  const [password, setPassword] = useState("");
  function generate() {
    try {
      setName(generateIdentifier(mode, Number(size), blocked.split(",")));
    } catch {
      toast.error("Confira o tamanho, as restrições e a disponibilidade da geração segura.");
    }
  }
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm font-medium">
          Formato
          <select
            className="mt-2 block h-10 w-full rounded-lg border bg-background px-2"
            value={mode}
            onChange={(e) => setMode(e.target.value as IdentifierMode)}
          >
            <option value="mixed">Letras e números</option>
            <option value="numbers">Somente números</option>
            <option value="letters">Somente letras, se compatível</option>
          </select>
        </label>
        <XuiCommercialNumber
          label="Caracteres do usuário"
          value={size}
          onChange={setSize}
          min={4}
          max={128}
        />
      </div>
      <label className="text-sm font-medium">
        Sequências a evitar na geração, separadas por vírgula
        <input
          className="mt-2 block h-10 w-full rounded-lg border bg-background px-3"
          autoComplete="off"
          maxLength={512}
          value={blocked}
          onChange={(e) => setBlocked(e.target.value)}
        />
      </label>
      <label htmlFor="suggest-user" className="text-sm font-medium">
        Usuário personalizado ou gerado
      </label>
      <div className="flex gap-2">
        <input
          id="suggest-user"
          className="min-w-0 flex-1 rounded-lg border bg-background px-3"
          autoComplete="off"
          maxLength={128}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <Button
          variant="outline"
          title="Gerar outro usuário"
          aria-label="Gerar outro usuário"
          onClick={generate}
        >
          <RefreshCw />
        </Button>
        <Button
          variant="outline"
          title="Copiar usuário"
          aria-label="Copiar usuário"
          disabled={!name}
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(name);
              toast.success("Usuário copiado.");
            } catch {
              toast.error("Não foi possível copiar.");
            }
          }}
        >
          <Copy />
        </Button>
      </div>
      <XuiStrongPasswordField value={password} onChange={setPassword} />
      {name && name === password && (
        <p role="alert">Use credenciais diferentes para usuário e senha.</p>
      )}
      <p className="text-xs text-muted-foreground">
        Ao fechar, os campos são descartados. O que foi copiado permanece na área de transferência
        do dispositivo.
      </p>
    </>
  );
}
export default function CredentialSuggestions() {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button size="sm">
          <KeyRound />
          Gerar sugestões
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-auto">
        <DialogHeader>
          <DialogTitle>Sugestões de acesso</DialogTitle>
          <DialogDescription>
            Geração local. Confira a disponibilidade do usuário, os limites e o formato aceito no
            servidor. Esta ferramenta não cadastra nem altera clientes no XUI.
          </DialogDescription>
        </DialogHeader>
        <Fields />
      </DialogContent>
    </Dialog>
  );
}
