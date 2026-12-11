/**
 * Show an error to the user: a toast, or an alert when the app has no toast
 * provider.
 * @param toast The app's toast function (`refs.__toast`), set while it renders
 * a toast provider.
 * @param title The headline.
 * @param description The detail under it.
 * @param id The toast id, so a repeated error replaces its toast.
 */
export default function showError(toast, title, description, id) {
  if (toast) {
    toast.error(title, { description, position: "top-center", id });
  } else {
    window.alert(`${title} ${description}`);
  }
}
