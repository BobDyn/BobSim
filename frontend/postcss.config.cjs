const prefix = require('postcss-prefix-selector');

module.exports = {
  plugins: [prefix({
    // Scope vendor defaults without increasing their selector specificity.
    prefix: ':where(.bs-ui)',
    includeFiles: [/blueprint\.css$/],
  })],
};
