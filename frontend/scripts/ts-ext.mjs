/** Résout les imports relatifs sans extension vers le fichier .ts (tests node). */
export async function resolve(specifier, context, nextResolve) {
  if (
    (specifier.startsWith("./") || specifier.startsWith("../")) &&
    !/\.(tsx?|jsx?|mjs|cjs|json|css)$/.test(specifier)
  ) {
    return nextResolve(`${specifier}.ts`, context);
  }
  return nextResolve(specifier, context);
}
