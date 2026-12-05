import java.util.ArrayList;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public final class MapKeySetIterationTest {
   private enum Layer {
      SOLID, CUTOUT, CUTOUT_MIPPED, TRANSLUCENT, TRIPWIRE, WEATHER
   }

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static <V> List<Layer> entryOrder(Map<Layer, V> map) {
      List<Layer> order = new ArrayList<>();
      for (Map.Entry<Layer, V> entry : map.entrySet()) {
         order.add(entry.getKey());
      }
      return order;
   }

   private static <V> List<Layer> keyOrder(Map<Layer, V> map) {
      List<Layer> order = new ArrayList<>();
      for (Layer key : map.keySet()) {
         check(map.get(key) != null, "keySet key must resolve to its original value");
         order.add(key);
      }
      return order;
   }

   private static <V> void compare(Map<Layer, V> map, String label) {
      check(entryOrder(map).equals(keyOrder(map)),
         label + " keySet iteration must preserve the entrySet iteration order");
   }

   public static void main(String[] args) {
      EnumMap<Layer, Integer> enumMap = new EnumMap<>(Layer.class);
      enumMap.put(Layer.TRANSLUCENT, 4);
      enumMap.put(Layer.SOLID, 0);
      enumMap.put(Layer.WEATHER, 5);
      enumMap.put(Layer.CUTOUT, 1);
      compare(enumMap, "EnumMap");

      LinkedHashMap<Layer, Integer> linkedMap = new LinkedHashMap<>();
      linkedMap.put(Layer.WEATHER, 5);
      linkedMap.put(Layer.SOLID, 0);
      linkedMap.put(Layer.CUTOUT_MIPPED, 2);
      linkedMap.put(Layer.TRANSLUCENT, 4);
      compare(linkedMap, "LinkedHashMap");

      HashMap<Layer, Integer> hashMap = new HashMap<>();
      hashMap.put(Layer.TRIPWIRE, 3);
      hashMap.put(Layer.WEATHER, 5);
      hashMap.put(Layer.SOLID, 0);
      hashMap.put(Layer.CUTOUT, 1);
      hashMap.put(Layer.TRANSLUCENT, 4);
      compare(hashMap, "HashMap");

      System.out.println("MapKeySetIterationTest PASS maps=3 iterationOrderPreserved=true valueLookup=true");
   }
}
