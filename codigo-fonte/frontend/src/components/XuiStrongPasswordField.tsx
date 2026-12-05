import { useId, useState } from "react";

import { Eye, EyeOff, Copy, KeyRound, RefreshCw, ShieldCheck, X } from "lucide-react";

import { generateStrongPassword, passwordComposition } from "../lib/xuiStrongPassword";

interface Props {
  value: string;
  onChange: (value: string) => void;
  label?: string;
  disabled?: boolean;
  required?: boolean;
  editing?: boolean;
  minimum?: number;
  maximum?: number;
}

export function XuiStrongPasswordField({
  value,
  onChange,
  label = "Senha",
  disabled = false,
  required = false,
  editing = false,
  minimum = 8,
  maximum = 256,
}: Props) {
  const id = useId();

  const [visible, setVisible] = useState(false);
  const [suggestion, setSuggestion] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");

  const composition = passwordComposition(value);

  function suggest() {
    if (disabled) return;

    try {
      setSuggestion(generateStrongPassword(24));
      setError("");
    } catch {
      setError("Geração segura indisponível.");
    }
  }

  function applySuggestion() {
    if (!suggestion || disabled) return;

    onChange(suggestion);
    setSuggestion("");
    setCopied(false);
    setVisible(false);
    setError("");
  }

  async function copyPassword() {
    if (!value || disabled) return;

    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setError("");
    } catch {
      setError("Não foi possível copiar automaticamente.");
    }
  }

  const iconButton =
    "inline-flex h-10 w-10 shrink-0 items-center " +
    "justify-center rounded-lg border border-border " +
    "bg-background text-muted-foreground " +
    "transition-all duration-200 hover:border-primary/50 " +
    "hover:text-primary disabled:opacity-40 " +
    "disabled:cursor-not-allowed " +
    "focus-visible:outline-none focus-visible:ring-2 " +
    "focus-visible:ring-primary";

  const strengthColors = ["bg-destructive", "bg-amber-500", "bg-lime-500", "bg-emerald-500"];

  return (
    <div className="space-y-2">
      <label htmlFor={id} className="text-sm font-medium text-foreground">
        {label}
        {required ? " *" : ""}
      </label>

      <div className="flex items-center gap-1.5">
        <input
          id={id}
          type={visible ? "text" : "password"}
          value={value}
          autoComplete="new-password"
          spellCheck={false}
          autoCapitalize="none"
          disabled={disabled}
          required={required}
          minLength={required ? minimum : undefined}
          maxLength={maximum}
          placeholder={editing ? "Deixe vazio para manter a senha" : "Digite ou gere uma senha"}
          onFocus={() => {
            if (!value && !suggestion) suggest();
          }}
          onChange={(event) => {
            onChange(event.target.value);
            setSuggestion("");
            setCopied(false);
            setError("");
          }}
          className={
            "h-10 min-w-0 flex-1 rounded-lg border " +
            "border-input bg-background px-3 text-sm " +
            "outline-none transition-all " +
            "focus:ring-2 focus:ring-primary/40"
          }
        />

        <button
          type="button"
          disabled={disabled}
          title={visible ? "Ocultar senha" : "Exibir senha"}
          aria-label={visible ? "Ocultar senha" : "Exibir senha"}
          onClick={() => setVisible(!visible)}
          className={iconButton}
        >
          {visible ? <EyeOff size={17} /> : <Eye size={17} />}
        </button>

        <button
          type="button"
          disabled={disabled || !value}
          title="Copiar senha"
          aria-label="Copiar senha"
          onClick={copyPassword}
          className={iconButton}
        >
          <Copy size={17} />
        </button>

        <button
          type="button"
          disabled={disabled}
          title="Sugerir senha forte"
          aria-label="Sugerir senha forte"
          aria-expanded={Boolean(suggestion)}
          onClick={suggest}
          className={iconButton + " border-primary/30 text-primary"}
        >
          <KeyRound size={17} />
        </button>
      </div>

      {suggestion && !disabled && (
        <div
          className={
            "space-y-3 rounded-xl border " +
            "border-primary/30 bg-primary/5 p-3 " +
            "animate-in fade-in-0 slide-in-from-top-2"
          }
        >
          <div className="flex items-center gap-2">
            <ShieldCheck size={18} className="text-emerald-500" />

            <strong className="flex-1 text-sm">Sugestão de senha forte</strong>

            <button
              type="button"
              title="Fechar sugestão"
              aria-label="Fechar sugestão"
              onClick={() => setSuggestion("")}
              className="text-muted-foreground"
            >
              <X size={16} />
            </button>
          </div>

          <div
            className={
              "break-all rounded-lg border " +
              "border-border bg-background p-3 " +
              "font-mono text-sm"
            }
          >
            {visible ? suggestion : "••••••••••••••••"}
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={applySuggestion}
              className={
                "flex-1 rounded-lg bg-primary " +
                "px-3 py-2 text-sm font-semibold " +
                "text-primary-foreground " +
                "transition-opacity hover:opacity-90"
              }
            >
              Usar senha sugerida
            </button>

            <button
              type="button"
              title="Gerar outra senha"
              onClick={suggest}
              className={
                "flex items-center gap-2 rounded-lg " +
                "border border-border px-3 py-2 " +
                "text-sm hover:bg-muted"
              }
            >
              <RefreshCw size={15} />
              Outra senha
            </button>
          </div>

          <p className="text-xs text-muted-foreground">
            24 caracteres gerados com Web Crypto. Use o ícone de olho para ver a sugestão.
          </p>
        </div>
      )}

      {value && (
        <>
          <div className="flex gap-1">
            {[0, 1, 2, 3].map((index) => (
              <div
                key={index}
                className={
                  "h-1 flex-1 rounded-full " +
                  "transition-colors duration-300 " +
                  (index < composition.score ? strengthColors[composition.score - 1] : "bg-muted")
                }
              />
            ))}
          </div>

          <p className="text-xs text-muted-foreground">
            {composition.score === 4
              ? "Critérios de composição atendidos."
              : "Recomendamos uma senha de 24 caracteres."}
          </p>
        </>
      )}

      {copied && (
        <p role="status" className="text-xs text-emerald-500">
          Senha copiada.
        </p>
      )}

      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
