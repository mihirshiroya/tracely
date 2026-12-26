export const selected = sessionStorage.getItem("project") || "demo";
export const project = "/v1/projects/" + encodeURIComponent(selected);
export function switchProject(id: string) {
  sessionStorage.setItem("project", id);
  location.replace("/");
}
