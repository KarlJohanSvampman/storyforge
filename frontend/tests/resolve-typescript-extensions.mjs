/**
 * Resolve extensionless relative TypeScript imports when running source-level
 * Node tests. Vite already resolves these imports in the browser build; Node's
 * native type stripping intentionally does not perform extension probing.
 */
export async function resolve(specifier, context, nextResolve) {
  try {
    return await nextResolve(specifier, context);
  } catch (error) {
    if (
      error?.code === "ERR_MODULE_NOT_FOUND" &&
      specifier.startsWith(".") &&
      !/\\.[cm]?tsx?$/.test(specifier)
    ) {
      return nextResolve(`${specifier}.ts`, context);
    }
    throw error;
  }
}
