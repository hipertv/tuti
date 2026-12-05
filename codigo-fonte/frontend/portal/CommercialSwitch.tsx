import type { InputHTMLAttributes } from "react";
import "./CommercialSwitch.css";

type Props = Omit<
  InputHTMLAttributes<HTMLInputElement>,
  "type" | "role"
>;

export default function CommercialSwitch(props: Props) {
  const { className, ...inputProps } = props;

  return (
    <span className="commercial-switch">
      <input
        {...inputProps}
        type="checkbox"
        role="switch"
        className={[
          "commercial-switch-input",
          className
        ].filter(Boolean).join(" ")}
      />
      <span
        className="commercial-switch-track"
        aria-hidden="true"
      >
        <span className="commercial-switch-thumb" />
      </span>
    </span>
  );
}
