/** Mount the admin console and reset its workspace whenever the active actor changes. */
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { actors, type Actor } from "./api";
import { Register } from "./Register";
import "./console.css";

function App() {
  const [actor, setActor] = useState<Actor>("alice@east.test");
  return (
    <>
      <header className="mast">
        <div className="bar">
          <div className="brand">
            <span className="mark" aria-hidden="true">
              ≈
            </span>
            Ocean AI Labs
          </div>
          <label>
            <span>Administrator</span>
            <select value={actor} onChange={(e) => setActor(e.target.value as Actor)}>
              {Object.keys(actors).map((email) => (
                <option key={email}>{email}</option>
              ))}
            </select>
          </label>
        </div>
      </header>
      <Register key={actor} actor={actor} />
    </>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
