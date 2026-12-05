import 'package:flutter/material.dart';
import 'package:flutter_contacts/flutter_contacts.dart';
import '../../theme/app_theme.dart';

/// Number field with a "pick from contacts" button.
/// Contacts permission is asked for only when the button is pressed.
class NumberField extends StatelessWidget {
  final TextEditingController controller;
  final String label;

  const NumberField(
      {super.key, required this.controller, this.label = 'Phone number'});

  Future<void> _pick(BuildContext context) async {
    final messenger = ScaffoldMessenger.of(context);
    final status =
        await FlutterContacts.permissions.request(PermissionType.read);
    if (status != PermissionStatus.granted &&
        status != PermissionStatus.limited) {
      messenger.showSnackBar(
          const SnackBar(content: Text('Contacts permission was not given.')));
      return;
    }
    final contact = await FlutterContacts.native
        .showPicker(properties: {ContactProperty.phone});
    final phones = contact?.phones ?? const <Phone>[];
    if (phones.isEmpty) {
      if (contact != null) {
        messenger.showSnackBar(
            const SnackBar(content: Text('This contact has no number.')));
      }
      return;
    }
    controller.text = phones.first.normalizedNumber ?? phones.first.number;
  }

  @override
  Widget build(BuildContext context) {
    return TextField(
      controller: controller,
      keyboardType: TextInputType.phone,
      style: const TextStyle(color: Colors.white, fontSize: 20),
      decoration: InputDecoration(
        labelText: label,
        hintText: '012-345 6789',
        border: const OutlineInputBorder(),
        suffixIcon: IconButton(
          tooltip: 'Pick from contacts',
          icon: const Icon(Icons.contacts, color: AppTheme.accentLight),
          onPressed: () => _pick(context),
        ),
      ),
    );
  }
}
