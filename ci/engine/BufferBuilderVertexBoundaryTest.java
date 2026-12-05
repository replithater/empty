public final class BufferBuilderVertexBoundaryTest {
   private enum EndEffect {
      NONE,
      INCOMPLETE_VERTEX_ERROR,
      DUPLICATE_LINE_VERTEX
   }

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   // The behavior performed by BufferBuilder.endLastVertex().
   private static EndEffect legacyEffect(int vertices, int elementsToFill, boolean lines) {
      if (vertices != 0) {
         if (elementsToFill != 0) return EndEffect.INCOMPLETE_VERTEX_ERROR;
         if (lines) return EndEffect.DUPLICATE_LINE_VERTEX;
      }
      return EndEffect.NONE;
   }

   // The exact guard installed in BufferBuilder.beginVertex().
   private static boolean optimizedCallsEndLastVertex(int vertices, int elementsToFill, boolean lines) {
      return elementsToFill != 0 || (vertices != 0 && lines);
   }

   private static EndEffect optimizedEffect(int vertices, int elementsToFill, boolean lines) {
      return optimizedCallsEndLastVertex(vertices, elementsToFill, lines)
            ? legacyEffect(vertices, elementsToFill, lines) : EndEffect.NONE;
   }

   public static void main(String[] args) {
      int[] vertexCounts = { 0, 1, 4, 17 };
      int[] elementMasks = { 0, 1, 0x55 };
      boolean[] lineTopology = { false, true };
      int cases = 0;
      int skippedNoOps = 0;
      int retainedErrors = 0;
      int retainedLineDuplicates = 0;

      for (int vertices : vertexCounts) {
         for (int elementsToFill : elementMasks) {
            for (boolean lines : lineTopology) {
               EndEffect legacy = legacyEffect(vertices, elementsToFill, lines);
               EndEffect optimized = optimizedEffect(vertices, elementsToFill, lines);
               check(legacy == optimized, "behavior changed for vertices=" + vertices
                     + " elementsToFill=" + elementsToFill + " lines=" + lines);
               if (!optimizedCallsEndLastVertex(vertices, elementsToFill, lines) && legacy == EndEffect.NONE) {
                  ++skippedNoOps;
               }
               if (optimized == EndEffect.INCOMPLETE_VERTEX_ERROR) ++retainedErrors;
               if (optimized == EndEffect.DUPLICATE_LINE_VERTEX) ++retainedLineDuplicates;
               ++cases;
            }
         }
      }

      check(!optimizedCallsEndLastVertex(12, 0, false),
            "completed QUADS/TRIANGLES vertices must skip endLastVertex");
      check(optimizedCallsEndLastVertex(12, 1, false),
            "incomplete non-line vertices must still be validated");
      check(optimizedCallsEndLastVertex(12, 0, true),
            "completed LINES vertices must still be duplicated");
      check(!optimizedCallsEndLastVertex(0, 0, true),
            "the first line vertex has no predecessor to duplicate");
      check(skippedNoOps > 0 && retainedErrors > 0 && retainedLineDuplicates > 0,
            "test must cover skipped no-ops, incomplete errors, and line duplication");

      System.out.println("BufferBuilderVertexBoundaryTest PASS cases=" + cases
            + " skippedNoOps=" + skippedNoOps + " incompleteErrors=" + retainedErrors
            + " lineDuplicates=" + retainedLineDuplicates);
   }
}
