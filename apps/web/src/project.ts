const linked = new URLSearchParams(location.search).get("project");
export const selected =
  (linked && /^[a-z][a-z0-9-]{2,48}$/.test(linked) && linked) ||
  sessionStorage.getItem("project") ||
  "demo";
export const project = "/v1/projects/" + encodeURIComponent(selected);
export function switchProject(id: string) {
  sessionStorage.setItem("project", id);
  location.replace("/");
}
