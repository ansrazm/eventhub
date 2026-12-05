/** Build CSS with the Tailwind standalone CLI (no Node needed): see README "Frontend". */
module.exports = {
  content: ["./apps/web/templates/**/*.html", "./apps/web/forms.py"],
  theme: { extend: {} },
  plugins: [],
};
