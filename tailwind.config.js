/** Build CSS with the Tailwind standalone CLI (no Node needed): see README "Frontend". */
module.exports = {
  content: ["./apps/web/templates/**/*.html", "./apps/web/forms.py", "./apps/web/static/web/js/*.js"],
  theme: { extend: {} },
  plugins: [],
};
