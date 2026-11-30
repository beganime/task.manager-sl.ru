import { Image, StyleSheet, View } from "react-native";

export function BrandLogo({ size = 48 }: { size?: number }) {
  return (
    <View style={[styles.frame, { width: size, height: size, borderRadius: Math.round(size * 0.28) }]}>
      <Image
        accessibilityLabel="Elite Task"
        source={require("../../assets/branding/icon.png")}
        resizeMode="cover"
        style={{ width: size, height: size }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  frame: { overflow: "hidden" },
});
