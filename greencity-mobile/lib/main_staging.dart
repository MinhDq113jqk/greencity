import 'package:material_ui/material_ui.dart';

import 'app/app.dart';
import 'app/app_config.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(
    GreenCityResidentApp(
      config: AppConfig.forEnvironment(AppEnvironment.staging),
    ),
  );
}
