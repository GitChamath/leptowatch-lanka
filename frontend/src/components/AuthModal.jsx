import { useState } from "react";

/** Clean in-app modal for officer token entry or outlier count confirmation. */
export default function AuthModal({ req, onResolve }) {
  const [token, setToken] = useState("");
  if (!req) return null;
  const isAuth = req.kind === "auth";

  const submit = (e) => {
    e.preventDefault();
    if (isAuth) onResolve(token.trim() || null);
    else onResolve(true);
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="lw-modal-title">
      <form className="modal-card" onSubmit={submit}>
        <h3 id="lw-modal-title">{isAuth ? "Officer token required" : "Confirm unusually high count"}</h3>
        <p className="note">
          {isAuth
            ? "This server requires an officer token to save district case counts."
            : `${req.message}. Submit this count anyway?`}
        </p>
        {isAuth && (
          <input
            type="password"
            autoFocus
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Enter officer token"
            aria-label="Officer token"
          />
        )}
        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={() => onResolve(isAuth ? null : false)}>Cancel</button>
          <button type="submit" className="btn">{isAuth ? "Save & retry" : "Confirm & save"}</button>
        </div>
      </form>
    </div>
  );
}
