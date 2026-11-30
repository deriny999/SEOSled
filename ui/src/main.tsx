import { createRoot } from "react-dom/client";
import App from "./App";
import "./visual/tokens.css";
import "./styles.css";
import "./visual/visual.css";
import "./visual/professional.css";

const fragment = new URLSearchParams(location.hash.slice(1));
const supplied = fragment.get("session");
if (supplied) {
  sessionStorage.setItem("seosled-session", supplied);
  history.replaceState(null, "", location.pathname + location.search);
}
createRoot(document.getElementById("root")!).render(<App />);
