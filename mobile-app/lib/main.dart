import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'ui/connect_screen.dart';
import 'ui/theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await SystemChrome.setPreferredOrientations(const [
    DeviceOrientation.landscapeLeft,
    DeviceOrientation.landscapeRight,
  ]);
  await SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
  runApp(const PhoneGamepadApp());
}

class PhoneGamepadApp extends StatelessWidget {
  const PhoneGamepadApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Control para PC',
      debugShowCheckedModeBanner: false,
      theme: buildPadTheme(),
      home: const ConnectScreen(),
    );
  }
}
